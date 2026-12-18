# 嘉立创EDA专业版v4.1.128 Source/Manufacture/PCB API实测笔记

- `DMT_Project.createProject`：新建工程不自带原理图或PCB，须接着调用`DMT_Schematic.createSchematic`与`DMT_Board.createBoard`（或在无参`createBoard()`创建配对后回读），并配合`DMT_Project.waitForReady()`等待工程树刷新。
- `LIB_Device.batchSearchDevices`（自`v4.1.103`起）：CLI批量选型首选接口，一次返回器件`uuid`、`displayTitle`、关联`symbol`与`footprint`。
- `LIB_Symbol.getGeometry`（自`v4.1.91`起）：放置器件前读取`bodyBBox`、`fullBBox`、`pins`相对坐标与文本锚点，避免压线与重叠。
- `SCH_SourcePrimitiveComponent.add`（自`v4.1.83`起）：入参必带`projectId`、`schematicName`、`pageName`、`libraryUuid`、`name`、`x`、`y`；`properties`禁止传入内部维护保留键（`Symbol`/`Device`/`Footprint`/`Unique ID`等）。
- `SCH_SourcePin.getGeometry`（自`v4.1.91`起）：放置后回读每个引脚的绝对`x`/`y`、`side`（`left`/`right`/`top`/`bottom`）、`length`、`direction`与`bodyBBox`，严格按引脚坐标引出正交导线。
- `SCH_SourcePrimitiveWire.add`：折线点须水平或垂直，端点必须精确重合引脚坐标，不会自动吸附。
- `SCH_SourcePrimitiveComponent.addNetFlag`：`rotation=0`时电源符号(`Power`)朝上引脚在下，地符号(`Ground`)朝下引脚在上。
- `SCH_SourcePin.setNoConnect`：对刻意不接的引脚显式置`noConnect: true`，防止DRC报`CHECKFLOATPIN`。
- `SCH_SourceDocument.waitForPersistReady({ projectId })`与`SCH_Document.waitForAllDocsConsistent()`：分别等待磁盘落盘与画布重建；调用`SCH_Drc.check`、`SCH_ManufactureData.getNetlistFile`前须先等画布一致。
- `SCH_ManufactureData.getBomFile` / `getNetlistFile` / `getPngFile`：返回`File | Blob`，可通过`SYS_FileSystem.saveFileToFileSystem`写入本地或转base64返回给Python落盘。
- `PCB_Document.importChanges(undefined, true)`：无头/非交互方式从关联原理图全量导入变更到PCB。
