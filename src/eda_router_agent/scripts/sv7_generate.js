// Executed via `lceda-pro invoke --code-file` (async function body).
const args = __CLI__.args || {};
const projectFriendlyName = args.projectFriendlyName || 'SV7智能电源守护板';
const projectName = args.projectName || ('sv7-powerguard-' + Date.now());
const components = args.components || [];
const pinConnections = args.pinConnections || [];
const stubLength = Number(args.stubLength || 30);

let stage = 'init';
try {
const sleep = (ms) => new Promise((resolve) => eda.sys_Timer.setTimeoutTimer('sv7-' + Math.random(), ms, resolve));

const toBase64 = async (fileOrBlob) => {
  if (!fileOrBlob) return null;
  const buf = await fileOrBlob.arrayBuffer();
  const bytes = new Uint8Array(buf);
  let binary = '';
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
};

// 1. Resolve active project (opened via `lceda-pro open`) or create a fresh .eprj3 project.
let projectId = null;
let boardName = null;
if (args.useCurrentProject) {
  let cur = null;
  for (let attempt = 0; attempt < 20; attempt++) {
    await eda.dmt_Project.waitForReady().catch(() => false);
    cur = await eda.dmt_Project.getCurrentProjectInfo().catch(() => null);
    if (cur && cur.uuid) break;
    await sleep(500);
  }
  if (!cur || !cur.uuid) {
    throw new Error('getCurrentProjectInfo returned empty in opened session after waiting');
  }
  projectId = cur.uuid;
} else {
  projectId = await eda.dmt_Project.createProject(
    projectFriendlyName,
    projectName,
    undefined,
    undefined,
    'SV7小主机智能电源守护板：来电延时自启 + USB 5V状态检测防误触 + 光耦隔离PWRSW + 看门狗',
    undefined,
    'eprj3'
  );
  if (!projectId) {
    throw new Error('dmt_Project.createProject failed (returned undefined)');
  }
  await sleep(1200);
  const opened = await eda.dmt_Project.openProject(projectId);
  if (!opened) {
    throw new Error('dmt_Project.openProject failed for ' + projectId);
  }
  await sleep(1000);
  await eda.dmt_Project.waitForReady().catch(() => false);
}

let schematics = await eda.dmt_Schematic.getAllSchematicsInfo().catch(() => []);
if (!schematics || schematics.length === 0) {
  boardName = await eda.dmt_Board.createBoard();
  if (!boardName) {
    throw new Error('dmt_Board.createBoard failed');
  }
  await sleep(800);
  await eda.dmt_Project.waitForReady().catch(() => false);
  schematics = await eda.dmt_Schematic.getAllSchematicsInfo();
} else {
  const boards = await eda.dmt_Board.getAllBoardsInfo().catch(() => []);
  boardName = boards && boards[0] ? boards[0].name : null;
}

if (!schematics || schematics.length === 0) {
  throw new Error('No schematic found after createBoard()');
}
let sch = schematics[schematics.length - 1];
let page = (sch.page && sch.page[0]) || (await eda.dmt_Schematic.getAllSchematicPagesInfo())[0];
if (!page) {
  throw new Error('No schematic page found');
}
// Ensure a clean empty page if re-running on an existing project
stage = 'check-existing-u1';
const existingU1 = await eda.sch_SourcePrimitiveComponent.get({
  projectId,
  schematicName: sch.name,
  pageName: page.name,
  designator: 'U1',
}).catch(() => null);
if (existingU1 && existingU1.ok && existingU1.value) {
  const freshBoard = await eda.dmt_Board.createBoard();
  if (!freshBoard) {
    throw new Error('Failed to create clean board for re-run');
  }
  boardName = freshBoard;
  await sleep(800);
  await eda.dmt_Project.waitForReady().catch(() => false);
  const allSch = await eda.dmt_Schematic.getAllSchematicsInfo();
  sch = allSch[allSch.length - 1];
  page = sch.page[0];
}
const identity = {
  projectId,
  schematicName: sch.name,
  pageName: page.name,
};

// 2. Resolve LCSC devices and place components via Source API.
stage = 'place-components';
const deviceCache = {};
const placed = {};
const placementErrors = [];

for (const comp of components) {
  const lcscId = comp.lcscId || comp.lcsc_id;
  if (!lcscId) {
    throw new Error(`Missing lcscId on component ${comp.designator}`);
  }
  let dev = deviceCache[lcscId];
  if (!dev) {
    dev = await eda.lib_Device.getByLcscIds(lcscId);
    if (!dev || !dev.libraryUuid || !dev.name) {
      throw new Error(`Device lookup failed for LCSC ${lcscId} (${comp.designator})`);
    }
    deviceCache[lcscId] = dev;
  }
  const addOpts = {
    ...identity,
    libraryUuid: dev.libraryUuid,
    name: dev.name,
    x: comp.x,
    y: comp.y,
    designator: comp.designator,
    rotation: comp.rotation || 0,
    mirror: Boolean(comp.mirror || false),
  };
  let res = await eda.sch_SourcePrimitiveComponent.add(addOpts);
  if (!res || !res.ok) {
    placementErrors.push({ designator: comp.designator, error: res ? res.error : 'no response' });
    continue;
  }
  placed[comp.designator] = {
    primitiveId: res.value.primitiveId,
    designator: res.value.designator,
    lcscId,
    deviceName: dev.name,
    x: comp.x,
    y: comp.y,
  };
}

if (placementErrors.length > 0) {
  throw new Error('Component placement failed: ' + JSON.stringify(placementErrors));
}

// 3. Query exact pin geometry and wire stubs / net labels / power flags / NoConnect.
stage = 'wire-pins';
const connByDesignatorPin = {};
for (const c of pinConnections) {
  connByDesignatorPin[`${c.designator}:${String(c.pinNumber)}`] = c;
}

const wireResults = [];
const wireErrors = [];
const ncResults = [];

const stubEndpoint = (pin) => {
  const x = Number(pin.x);
  const y = Number(pin.y);
  switch (pin.side) {
    case 'left': return [x - stubLength, y];
    case 'right': return [x + stubLength, y];
    case 'top': return [x, y + stubLength];
    case 'bottom': return [x, y - stubLength];
    default: return [x + stubLength, y];
  }
};

for (const comp of components) {
  const pInfo = placed[comp.designator];
  const geomRes = await eda.sch_SourcePin.getGeometry({
    ...identity,
    primitiveId: pInfo.primitiveId,
  });
  if (!geomRes || !geomRes.ok) {
    throw new Error(`getGeometry failed for ${comp.designator}: ${JSON.stringify(geomRes)}`);
  }
  const pins = geomRes.value || [];
  pInfo.pinCount = pins.length;

  for (const pin of pins) {
    const key = `${comp.designator}:${String(pin.pinNumber)}`;
    const conn = connByDesignatorPin[key];
    if (!conn) {
      const pinId = pin.pinId || pin.id;
      if (pinId) {
        try {
          const ncRes = await eda.sch_SourcePin.setNoConnect({
            ...identity,
            primitiveId: pInfo.primitiveId,
            pinId,
            noConnect: true,
          });
          ncResults.push({ key, ok: Boolean(ncRes && ncRes.ok), err: ncRes && !ncRes.ok ? ncRes.error : null });
        } catch (ncErr) {
          ncResults.push({ key, ok: false, err: String(ncErr) });
        }
      }
      continue;
    }

    const [x2, y2] = stubEndpoint(pin);
    const wireOpts = {
      ...identity,
      line: [pin.x, pin.y, x2, y2],
    };
    if (!conn.flagType) {
      wireOpts.net = conn.net;
    }
    const wRes = await eda.sch_SourcePrimitiveWire.add(wireOpts);
    if (!wRes || !wRes.ok) {
      wireErrors.push({ key, net: conn.net, error: wRes ? wRes.error : 'no response' });
      continue;
    }
    wireResults.push({ key, net: conn.net, primitiveId: wRes.value.primitiveId });

    if (conn.flagType) {
      let flagRot = 0;
      if (conn.flagType === 'Power' && pin.side === 'bottom') flagRot = 180;
      if (conn.flagType === 'Ground' && pin.side === 'top') flagRot = 180;
      const fRes = await eda.sch_SourcePrimitiveComponent.addNetFlag({
        ...identity,
        type: conn.flagType,
        net: conn.net,
        x: x2,
        y: y2,
        rotation: flagRot,
      });
      if (!fRes || !fRes.ok) {
        wireErrors.push({ key, flag: conn.flagType, error: fRes ? fRes.error : 'no response' });
      }
    }
  }
}

if (wireErrors.length > 0) {
  throw new Error('Wiring errors encountered: ' + JSON.stringify(wireErrors.slice(0, 10)));
}

// 4. Open schematic document, await persistence + canvas consistency, save & run DRC.
stage = 'drc-and-save';
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(() => null);
const schTabId = await eda.dmt_EditorControl.openDocument(page.uuid);
if (schTabId) {
  await eda.dmt_EditorControl.waitForDocumentReady(schTabId).catch(() => false);
  await eda.dmt_EditorControl.activateDocument(schTabId).catch(() => false);
  await eda.dmt_EditorControl.zoomToAllPrimitives().catch(() => false);
}
await eda.sch_Document.waitForAllDocsConsistent().catch(() => false);
await sleep(1200);
await eda.sch_Document.save().catch(() => false);

const drcVerbose = await eda.sch_Drc.check(true, false, true).catch((e) => ({ err: String(e) }));
const drcStrictBool = await eda.sch_Drc.check(true, false, false).catch(() => false);

// 5. Export BOM, Netlist, and Schematic PNG.
stage = 'export-artifacts';
let bomCsvBase64 = null;
let netlistBase64 = null;
let schPngBase64 = null;
let schPngName = null;

try {
  const bomFile = await eda.sch_ManufactureData.getBomFile('sv7_powerguard_bom', 'csv');
  bomCsvBase64 = await toBase64(bomFile);
} catch (e) {}

try {
  const nlFile = await eda.sch_ManufactureData.getNetlistFile('sv7_powerguard', 'Protel2');
  netlistBase64 = await toBase64(nlFile);
} catch (e) {
  try {
    const nlStr = await eda.sch_Netlist.getNetlist('JLCEDA');
    if (nlStr) {
      netlistBase64 = btoa(unescape(encodeURIComponent(nlStr)));
    }
  } catch (e2) {}
}

try {
  const pngFile = await eda.sch_ManufactureData.getPngFile('sv7_powerguard_sch', { width: 2400 });
  if (pngFile) {
    schPngName = pngFile.name || 'sv7_powerguard_sch.png';
    schPngBase64 = await toBase64(pngFile);
  }
} catch (e) {}

if (!schPngBase64 && schTabId) {
  try {
    const imgBlob = await eda.dmt_EditorControl.getCurrentRenderedAreaImage(schTabId);
    schPngName = 'sv7_powerguard_rendered.png';
    schPngBase64 = await toBase64(imgBlob);
  } catch (e) {}
}

// 6. Best-effort PCB import & preview screenshot.
const pcbStatus = { attempted: false, imported: false, componentCount: 0, error: null };
let pcbPngBase64 = null;
try {
  const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
  if (pcbs && pcbs.length > 0) {
    pcbStatus.attempted = true;
    const targetPcb = pcbs[pcbs.length - 1];
    const pcbTabId = await eda.dmt_EditorControl.openDocument(targetPcb.uuid);
    if (pcbTabId && (await eda.dmt_EditorControl.waitForDocumentReady(pcbTabId))) {
      await eda.dmt_EditorControl.activateDocument(pcbTabId);
      const imported = await eda.pcb_Document.importChanges(undefined, true);
      pcbStatus.imported = Boolean(imported);
      await sleep(1000);
      const pcbIds = await eda.pcb_PrimitiveComponent.getAllPrimitiveId().catch(() => []);
      pcbStatus.componentCount = Array.isArray(pcbIds) ? pcbIds.length : 0;
      if (pcbIds && pcbIds.length > 0) {
        const pcbComps = await eda.pcb_PrimitiveComponent.get(pcbIds).catch(() => []);
        if (pcbComps && pcbComps.length > 0) {
          const xs = pcbComps.map(c => Number(c.getState_X())).filter(Number.isFinite);
          const ys = pcbComps.map(c => Number(c.getState_Y())).filter(Number.isFinite);
          if (xs.length > 0 && ys.length > 0) {
            const minX = Math.min(...xs) - 180;
            const maxX = Math.max(...xs) + 180;
            const minY = Math.min(...ys) - 180;
            const maxY = Math.max(...ys) + 180;
            await eda.pcb_Document.navigateToRegion(minX, maxX, maxY, minY).catch(() => false);
          }
        }
      }
      await eda.dmt_EditorControl.zoomToAllPrimitives().catch(() => false);
      await sleep(500);
      await eda.pcb_Document.save().catch(() => false);
      const pcbBlob = await eda.dmt_EditorControl.getCurrentRenderedAreaImage(pcbTabId).catch(() => null);
      pcbPngBase64 = await toBase64(pcbBlob);
    }
  }
} catch (e) {
  pcbStatus.error = String(e);
}

// Re-activate schematic tab cleanly for user inspection.
if (schTabId) {
  await eda.dmt_EditorControl.activateDocument(schTabId).catch(() => false);
  await eda.dmt_EditorControl.zoomToAllPrimitives().catch(() => false);
}

const projInfo = await eda.dmt_Project.getProjectInfo(projectId).catch(() => null);

return {
  projectId,
  projectName,
  projInfo,
  identity,
  boardName,
  placedCount: Object.keys(placed).length,
  wireCount: wireResults.length,
  noConnectCount: ncResults.length,
  drcStrictBool,
  drcVerbose,
  pcbStatus,
  artifacts: {
    bomCsvBase64,
    netlistBase64,
    schPngName,
    schPngBase64,
    pcbPngBase64,
  },
};
} catch (err) {
  const msg = err && err.message ? err.message : String(err);
  throw new Error(`[stage: ${stage}] ${msg}`);
}
