// Executed via `lceda-pro invoke --code-file` (async function body).
const args = __CLI__.args || {};
const placements = args.placements || [];
const boardWidth = Number(args.boardWidth || 2000);
const boardHeight = Number(args.boardHeight || 1400);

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

// 3. Position all 18 footprints cleanly inside (0..boardWidth, 0..-boardHeight).
const placementByDes = {};
for (const p of placements) {
  placementByDes[p.designator] = p;
}
const compIds = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
const comps = await eda.pcb_PrimitiveComponent.get(compIds);
const moved = [];
const missed = [];

for (const c of comps || []) {
  const des = c.getState_Designator();
  const pid = c.getState_PrimitiveId();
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

await eda.pcb_Document.zoomToBoardOutline().catch(() => false);
await sleep(600);

// 4. Clear old auto-routed tracks if re-running, then auto-route (best effort).
await eda.pcb_Document.clearRouting().catch(() => false);
let autoRouteResult = null;
let autoRouteError = null;
try {
  autoRouteResult = await eda.pcb_Document.autoRouting();
} catch (e) {
  autoRouteError = String(e);
}
await sleep(800);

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
