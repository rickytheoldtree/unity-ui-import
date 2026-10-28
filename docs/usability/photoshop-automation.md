# Photoshop 一键调用验证

2026-10-28，Auto UI 0.3.1。

## 操作变化

在 EXE 打开原始导出包，进入「可选：PS 高保真」，点击「一键 PS 渲染并合并」。工具生成任务、调用本机 Photoshop、等待渲染、校验并合并结果。CLI 为 `AutoUI.exe photoshop-render <原始导出包目录>`。组装包随后重新生成。

无需用户手动启动 Photoshop 或进入脚本菜单，但 Photoshop 进程必须实际运行，窗口可能显示。当前使用 Windows 的 COM 接口；根据注册表选择 32/64 位 PowerShell，避免 EXE 与 Photoshop 位数不同导致接口找不到。PowerShell 辅助进程隐藏窗口，不代表 Photoshop 本身无窗口。

## 保护与兼容

- 不自动关闭 Photoshop，不保存或关闭用户原有文档；渲染脚本处理临时副本，结束恢复原活动文档及临时修改的显示/单位设置。
- 自动运行不弹出脚本的完成/失败提示框，通过 EXE 状态返回；手动脚本仍保留提示。
- 文件锁和命名互斥量防止多个自动任务并发操作同一个 PS。
- 每次生成任务都有独立 jobId。即使源 PSD 未变，本次失败也不能误合并上一次完成的 result.json。
- 超时默认 30 分钟；超时不合并结果、不强杀 PS，提示先检查 PS 状态。用户在任务中关闭 EXE，PS 已开始的操作可能继续。
- 保留手动脚本入口；自动化接口未注册、注册路径失效或 PS 无法启动时给出错误，不将失败标为成功。

## 本机验证结果

检测到的注册安装：Adobe Photoshop CC 2018（32 位），文件版本 19.0，安装在 `C:\Program Files (x86)\Adobe\Adobe Photoshop CC 2018 (32 Bit)`。

32 位 COM 实际连接返回 `0x80080005 / CO_E_SERVER_EXEC_FAILURE`。随后通过 Photoshop.exe 执行只读版本探针，程序立即退出，退出码 `0xC0000135`，没有执行探针。这表示启动时缺少依赖；只读检查本地依赖发现 `ahclient.dll` 引用 `amtlib.dll`，后者在已检查的应用根目录和常规 32 位系统目录中不存在。没有修改安装、注册表或下载替代 DLL。

以上为首次安装验证的失败记录。用户随后修复安装，再次检测到 `C:\Program Files\Adobe\Adobe Photoshop CC 2018\Photoshop.exe` 的 64 位接口，版本 19.0.0。

重新验证：测试前没有 Photoshop 进程，发布版 EXE 自动启动 PS，完成小样本 3 张切图、4 个节点的脚本渲染及回填；与参考图最大通道差为 0，reviewRequired=false。输出在 `output/ps_automation_trial/package`，执行记录为同级目录的 retry-stdout.txt、retry-stderr.txt。一键调用链路已在本机跑通；大文档效果和性能仍需单独验收。

Python 24 项检查通过，包括新增的“同一 PSD 上一次完整原生结果不得用于新任务”。发布版 EXE 实际调用了 32 位接口，返回退出码 1 和原始 COM 错误，已有 layout.json 内容保持不变；`output/ps_automation_trial/validation.json` 明确记录 nativeRenderPassed=false、priorLayoutUnchanged=true。这验证了失败保护，不代表原生渲染成功。桌面辅助进程仍报 sandbox setup refresh 错误，未完成窗口点击验证。

## 提速验证（七日签到，2026-10-28）

源 PSD 133 MB，86 张切图，Photoshop CC 2018（64 位）。

- 旧脚本：中途按 Esc 中止，7.7 分钟出 39 张，主文档切图约 30 秒/张。每张切图都逐个恢复全部图层的显示状态，耗时随图层数线性增长。
- 新脚本，全部 86 张交给 PS：81 秒。与旧脚本已完成的 13 张同名切图逐像素一致。
- 新脚本，默认只渲染需要 PS 的 57 张：55 秒。这 57 张与全量结果逐像素一致；跳过的 29 张与 PS 结果最大相差 1–3 个色阶（内嵌缩放图层最多 28，超过容差的像素约 0.1%）。重组图与参考图差异 5.06%，与全量 PS 相同（纯 psd-tools 为 19.4%）。
- 首轮实测发现矢量蒙版羽化未被识别（34 个形状图层，psd-tools 渲染成硬边），已加入 `maskFeather` 判定。
- 剩余 5% 差异集中在已由 PS 渲染的效果/调整层节点，是隔离渲染与整图合成的差别，与本次筛选无关，仍需人工检查。
