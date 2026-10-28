using System;
using System.IO;
using TMPro;
using UnityEditor;
using UnityEngine;
using UnityEngine.UI;

namespace AutoUI.Editor
{
    public sealed class AutoUiWindow : EditorWindow
    {
        private string manifestPath = "";
        private string outputRoot = "Assets/AutoUI/Generated";
        private bool acceptReview;
        private TMP_FontAsset fallbackFont;
        private GameObject imported;
        private string status = "先用 Auto UI 导出工具生成切图和 layout.json，再在此生成视觉 Prefab。";

        [MenuItem("Tools/Auto UI/第二步：组装 UI")]
        public static void Open() => GetWindow<AutoUiWindow>("Auto UI");

        private void OnGUI()
        {
            EditorGUILayout.LabelField("第二步 · 生成 uGUI 视觉 Prefab", EditorStyles.boldLabel);
            EditorGUILayout.HelpBox("生成资产由工具管理。业务脚本和 RicKit 面板请放在外层 Prefab，通过嵌套 Visual 接入。", MessageType.Info);
            EditorGUILayout.BeginHorizontal();
            manifestPath = EditorGUILayout.TextField("布局文件", manifestPath);
            if (GUILayout.Button("选择…", GUILayout.Width(70)))
            {
                var selected = EditorUtility.OpenFilePanel("选择导出包的 layout.json", "", "json");
                if (!string.IsNullOrEmpty(selected)) { manifestPath = selected; acceptReview = false; }
            }
            EditorGUILayout.EndHorizontal();
            outputRoot = EditorGUILayout.TextField("生成目录", outputRoot);
            fallbackFont = (TMP_FontAsset)EditorGUILayout.ObjectField("动态文字默认字体", fallbackFont, typeof(TMP_FontAsset), false);
            if (GUILayout.Button("打开效果报告") && File.Exists(manifestPath))
                Application.OpenURL(new Uri(Path.Combine(Path.GetDirectoryName(manifestPath), "report.html")).AbsoluteUri);
            acceptReview = EditorGUILayout.ToggleLeft("我已查看报告并确认接受待检查项", acceptReview);
            if (GUILayout.Button("生成 / 更新视觉 Prefab"))
            {
                try
                {
                    imported = AutoUiImporter.Import(manifestPath, outputRoot, acceptReview, fallbackFont);
                    Selection.activeObject = imported;
                    EditorGUIUtility.PingObject(imported);
                    status = "生成完成：" + AssetDatabase.GetAssetPath(imported);
                }
                catch (Exception exception) { status = exception.Message; Debug.LogException(exception); }
            }
            using (new EditorGUI.DisabledScope(imported == null))
                if (GUILayout.Button("放入预览 Canvas")) Preview();
            EditorGUILayout.HelpBox(status, MessageType.None);
        }

        private void Preview()
        {
            var canvas = new GameObject("AutoUI_Preview", typeof(RectTransform), typeof(Canvas), typeof(CanvasScaler), typeof(GraphicRaycaster));
            Undo.RegisterCreatedObjectUndo(canvas, "Preview Auto UI");
            canvas.GetComponent<Canvas>().renderMode = RenderMode.ScreenSpaceOverlay;
            var scaler = canvas.GetComponent<CanvasScaler>();
            scaler.uiScaleMode = CanvasScaler.ScaleMode.ScaleWithScreenSize;
            scaler.referenceResolution = ((RectTransform)imported.transform).sizeDelta;
            scaler.matchWidthOrHeight = 0;
            var instance = (GameObject)PrefabUtility.InstantiatePrefab(imported, canvas.transform);
            Undo.RegisterCreatedObjectUndo(instance, "Preview Auto UI");
            Selection.activeGameObject = instance;
        }
    }
}
