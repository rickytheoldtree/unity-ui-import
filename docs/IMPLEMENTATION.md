# 实施记录

## 两个阶段

1. 本地桌面程序/CLI 读取 PSD、PSB，生成 PNG、layout.json、原始图层信息和可视化检查报告。
2. 独立 Unity UPM 包读取导出包，生成 uGUI 视觉 Prefab。业务脚本通过外层 Prefab/嵌套 Prefab 接入。

在两个阶段之间新增可选的组装准备：对已有 PNG 和布局做筛选、语义命名、按钮指定和点击框整理，不重新读取源 PSD。输出仍遵循相同的引擎无关布局协议。

## 已检查的项目（2026-10-28）

- flappy_drop：Unity 2022.3.62f2；uGUI 1.0；TMP 3.2；RicKit.UI 4.1；YooAsset；主 Canvas 1080×1920、matchWidthOrHeight=0。
- dragonrescue_3d：Unity 2022.3.62f2；uGUI 1.0；TMP 3.2；RicKit.UI 4.0.2；Addressables；已有 PSD Importer 8.1.2。
- 两项目 UISettings 均继承 PopUIPanel，以序列化字段连接 Button、TMP_Text 等。自动生成工具只管理视觉资产，不猜测业务类和回调，也不覆盖现有面板。
- 两项目均已有未提交修改；本工具在独立 auto_ui Git 仓库开发，源项目只读参考。

## 技术选择

首版选择离线 Python 引擎 + Tk 桌面窗口 + PyInstaller Windows 分发。无需上传美术资源或部署服务；普通导出无需 Photoshop，同一个 CLI 可供 CI 或后续服务调用。复杂 Photoshop 特效不是第三方 PSD 渲染器的强项，因此记录风险、比较缓存原图与重组结果，Unity 默认拒绝未经确认的结果。已提供可选 Photoshop 原生脚本任务及结果回填，复用同一数据协议；脚本尚未在 Photoshop 实机验证。

节点统一用稳定图层 ID，与美术名字解耦；嵌入 PSD 通过智能对象实例 ID 形成命名空间。资源按规范化 RGBA 像素摘要命名，相同素材可以被多个节点复用，Unity 导入时可跨文档复用，同图不同九宫格通过 Sprite 变体共享底层纹理。保留 sourceName/sourcePath；普通名字不推测按钮语义，通过独立配置指定。有效 PSD layer ID 在重命名、移动后保持身份；缺少/重复 ID 时退化为路径序号身份并明确报告重排风险。

## 以真实导入驱动工具改进

v0.3 以“七日签到”作为第一轮试用，分别验证原包直接导入和语义整理后的导入，再把重复操作与错误反馈到桌面窗口及 Unity 导入器。记录包含复现方式、实际影响、解决方案、验证证据和未完成项，见 [试用记录](usability/checkin-trial.md)。后续页面复用同一记录方式，不能把专用签到配置当作通用的自动识别规则。

## AI skill

切图之后交给 Claude Code 的 `auto-ui-import` skill：源文件在 `skills/auto-ui-import/`，安装到用户目录后在任何 Unity 项目里可用。位置、行为边界和更新方法见 README 的“AI skill：auto-ui-import”一节。

## 项目适配（设计中）

导入结果要满足各个 Unity 项目自己的规范，但工具本身不写任何项目的规范。方案为通用层、页面配置、项目档案和 Unity 扩展点四部分，先出导入计划再写入，见 [项目适配设计（草案）](ADAPTER_DESIGN.md)。
