// Executed via `lceda-pro invoke --code-file` (async function body).
const args = __CLI__.args || {};
const placements = args.placements || [];
const mountingHoles = args.mountingHoles || [];
const boardWidth = Number(args.boardWidth || 2165);
const boardHeight = Number(args.boardHeight || 1417);

const sleep = (ms) => new Promise((resolve) => eda.sys_Timer.setTimeoutTimer('sv7-pcb-' + Math.random(), ms, resolve));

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

// 1. Open and activate latest PCB document in current project.
await eda.dmt_Project.waitForReady().catch(() => false);
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
if (!pcbs || pcbs.length === 0) {
  throw new Error('No PCB found in current project');
}
const targetPcb = pcbs[pcbs.length - 1];
const pcbTabId = await eda.dmt_EditorControl.openDocument(targetPcb.uuid);
if (!pcbTabId || !(await eda.dmt_EditorControl.waitForDocumentReady(pcbTabId))) {
  throw new Error('Failed to open target PCB document');
}
await eda.dmt_EditorControl.activateDocument(pcbTabId);
await sleep(500);

// 2. Replace any existing board-outline polylines on EPCB_LayerId.BOARD_OUTLINE (11).
const existingPolys = await eda.pcb_PrimitivePolyline.getAll().catch(() => []);
const outlineIdsToDelete = [];
for (const poly of existingPolys || []) {
  if (poly && typeof poly.getState_Layer === 'function' && poly.getState_Layer() === 11) {
    outlineIdsToDelete.push(poly.getState_PrimitiveId());
  }
}
if (outlineIdsToDelete.length > 0) {
  await eda.pcb_PrimitivePolyline.delete(outlineIdsToDelete).catch(() => false);
}

const outlinePoly = eda.pcb_MathPolygon.createPolygon([
  0, 0,
  'L', boardWidth, 0,
  boardWidth, -boardHeight,
  0, -boardHeight,
  0, 0,
]);
const createdOutline = await eda.pcb_PrimitivePolyline.create('', 11, outlinePoly, 10, false);
if (!createdOutline) {
  throw new Error('Failed to create PCB board outline on layer 11');
}

// 3. Clean old standalone mounting holes and copper pours before placing components.
const existingPours = await eda.pcb_PrimitivePour.getAll().catch(() => []);
if (existingPours && existingPours.length > 0) {
  const pourIdsDel = existingPours.map((p) => p.getState_PrimitiveId()).filter(Boolean);
  if (pourIdsDel.length > 0) {
    await eda.pcb_PrimitivePour.delete(pourIdsDel).catch(() => false);
  }
}

const existingPads = await eda.pcb_PrimitivePad.getAll().catch(() => []);
if (existingPads && existingPads.length > 0) {
  const holePadIds = existingPads
    .filter((p) => {
      const pn = p && typeof p.getState_PadNumber === 'function' ? String(p.getState_PadNumber() || '') : '';
      return /^H\d+$/.test(pn);
    })
    .map((p) => p.getState_PrimitiveId())
    .filter(Boolean);
  if (holePadIds.length > 0) {
    await eda.pcb_PrimitivePad.delete(holePadIds).catch(() => false);
  }
}

// 4. Position all footprints cleanly inside (0..boardWidth, 0..-boardHeight).
const placementByDes = {};
for (const p of placements) {
  placementByDes[p.designator] = p;
}
const compIds = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
const comps = await eda.pcb_PrimitiveComponent.get(compIds);
const moved = [];
const missed = [];
let j1CompPid = null;
let j1Final = null;

for (const c of comps || []) {
  const des = c.getState_Designator();
  const pid = c.getState_PrimitiveId();
  if (des === 'J1') {
    j1CompPid = pid;
  }
  const spec = placementByDes[des];
  if (!spec) {
    missed.push(des);
    continue;
  }
  await eda.pcb_PrimitiveComponent.modify(pid, {
    x: Number(spec.x),
    y: Number(spec.y),
    rotation: Number(spec.rotation || 0),
  });
  moved.push({ designator: des, x: Number(spec.x), y: Number(spec.y), rotation: Number(spec.rotation || 0) });
}

// Verify J1 Type-C orientation faces left (-X) and align front shell pins near left edge (x ~ 75 mil).
if (j1CompPid) {
  let j1Spec = placementByDes['J1'] || { x: 145, y: -708, rotation: 270 };
  let curRot = Number(j1Spec.rotation || 270);
  let curX = Number(j1Spec.x);
  const curY = Number(j1Spec.y);
  let j1Pads = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(j1CompPid).catch(() => []);
  const findPadX = (pads, nums) => {
    for (const p of pads || []) {
      const pn = p.getState_PadNumber ? String(p.getState_PadNumber()) : '';
      if (nums.includes(pn)) return Number(p.getState_X());
    }
    return null;
  };
  let sigX = findPadX(j1Pads, ['A1B12', 'B1A12', 'A4B9']);
  let frontX = findPadX(j1Pads, ['2', '3']);
  if (sigX !== null && frontX !== null && frontX >= sigX) {
    curRot = (curRot + 180) % 360;
    await eda.pcb_PrimitiveComponent.modify(j1CompPid, { x: curX, y: curY, rotation: curRot });
    j1Pads = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(j1CompPid).catch(() => []);
    sigX = findPadX(j1Pads, ['A1B12', 'B1A12', 'A4B9']);
    frontX = findPadX(j1Pads, ['2', '3']);
  }
  if (frontX !== null) {
    const targetFrontX = 95;
    curX = Math.round((curX + (targetFrontX - frontX)) * 10) / 10;
    await eda.pcb_PrimitiveComponent.modify(j1CompPid, { x: curX, y: curY, rotation: curRot });
    j1Pads = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(j1CompPid).catch(() => []);
    sigX = findPadX(j1Pads, ['A1B12', 'B1A12', 'A4B9']);
    frontX = findPadX(j1Pads, ['2', '3']);
  }
  j1Final = { x: curX, y: curY, rotation: curRot, sigX, frontX };
}

// Create 4 corner non-metallized M2 mounting holes (87 mil = 2.2mm drill, 140 mil pad).
const holeIds = [];
for (let i = 0; i < mountingHoles.length; i++) {
  const h = mountingHoles[i];
  const pad = await eda.pcb_PrimitivePad.create(
    12,
    'H' + (i + 1),
    Number(h[0]),
    Number(h[1]),
    0,
    ['ELLIPSE', 140, 140],
    '',
    ['ROUND', 87],
    0,
    0,
    0,
    false,
    0
  ).catch(() => null);
  if (pad && typeof pad.getState_PrimitiveId === 'function') {
    holeIds.push(pad.getState_PrimitiveId());
  }
}

await eda.pcb_Document.zoomToBoardOutline().catch(() => false);
await sleep(600);

// 5. Clear old auto-routed tracks, auto-route, then add Top/Bottom primary-side GND copper pours.
await eda.pcb_Document.clearRouting().catch(() => false);
let autoRouteResult = null;
let autoRouteError = null;
try {
  autoRouteResult = await eda.pcb_Document.autoRouting();
} catch (e) {
  autoRouteError = String(e);
}
await sleep(800);

const pourIds = [];
const pourMaxX = Math.max(400, boardWidth - 540);
const pourPoly = eda.pcb_MathPolygon.createPolygon([
  25, -25,
  'L', pourMaxX, -25,
  pourMaxX, -(boardHeight - 25),
  25, -(boardHeight - 25),
  25, -25,
]);
for (const layerId of [1, 2]) {
  const pour = await eda.pcb_PrimitivePour.create(
    'GND',
    layerId,
    pourPoly,
    'solid',
    false,
    'GND_POUR_L' + layerId,
    layerId,
    10,
    false
  ).catch(() => null);
  if (pour && typeof pour.getState_PrimitiveId === 'function') {
    pourIds.push(pour.getState_PrimitiveId());
  }
}
await eda.pcb_PrimitivePour.rebuildAllCopperRegions().catch(() => false);
await sleep(600);

// 5. Save and run PCB DRC.
await eda.pcb_Document.save().catch(() => false);
const drcStrictBool = await eda.pcb_Drc.check(true, false, false).catch(() => false);
const drcVerbose = await eda.pcb_Drc.check(true, false, true).catch((e) => ({ err: String(e) }));

// 6. Capture PCB editor canvas and 2D preview (bounded wait so previews never hang invoke).
await eda.pcb_Document.zoomToBoardOutline().catch(() => false);
await sleep(800);
const pcbCanvasPngBase64 = await toBase64(
  await eda.dmt_EditorControl.getCurrentRenderedAreaImage(pcbTabId).catch(() => null)
);

const withTimeout = (promise, ms) =>
  Promise.race([promise, sleep(ms).then(() => null)]);

let pcb2dPngBase64 = null;
try {
  const tab2d = await withTimeout(eda.dmt_EditorControl.openPcb2DPreview(pcbTabId), 6000);
  if (tab2d) {
    await withTimeout(eda.dmt_EditorControl.waitForDocumentReady(tab2d), 6000).catch(() => false);
    await eda.dmt_EditorControl.activateDocument(tab2d).catch(() => false);
    await sleep(1500);
    pcb2dPngBase64 = await toBase64(
      await withTimeout(eda.dmt_EditorControl.getCurrentRenderedAreaImage(tab2d), 6000).catch(() => null)
    );
  }
} catch (e) {}

const pcb3dPngBase64 = null;

// Return focus to main PCB tab.
await eda.dmt_EditorControl.activateDocument(pcbTabId).catch(() => false);
await eda.pcb_Document.zoomToBoardOutline().catch(() => false);

// 7. Export Gerber ZIP and Pick-and-Place CPL file.
let gerberZipBase64 = null;
let gerberName = 'sv7_powerguard_gerber.zip';
try {
  const gf = await eda.pcb_ManufactureData.getGerberFile('sv7_powerguard_gerber', false, 'mm');
  if (gf) {
    gerberName = gf.name || gerberName;
    gerberZipBase64 = await toBase64(gf);
  }
} catch (e) {}

let cplBase64 = null;
let cplName = 'sv7_powerguard_cpl.csv';
try {
  const cf = await eda.pcb_ManufactureData.getPickAndPlaceFile('sv7_powerguard_cpl');
  if (cf) {
    cplName = cf.name || cplName;
    cplBase64 = await toBase64(cf);
  }
} catch (e) {}

return {
  pcbUuid: targetPcb.uuid,
  pcbName: targetPcb.name,
  boardSizeMil: [boardWidth, boardHeight],
  j1Final,
  holeIds,
  pourIds,
  movedCount: moved.length,
  missed,
  autoRouteResult,
  autoRouteError,
  drcStrictBool,
  drcVerbose,
  artifacts: {
    pcbCanvasPngBase64,
    pcb2dPngBase64,
    pcb3dPngBase64,
    gerberName,
    gerberZipBase64,
    cplName,
    cplBase64,
  },
};
