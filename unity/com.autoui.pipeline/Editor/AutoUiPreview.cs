using System;
using System.IO;
using UnityEditor;
using UnityEngine;
using Object = UnityEngine.Object;

namespace AutoUI.Editor
{
    // Renders a UI prefab to PNG at its own size, so an import can be compared with the source design.
    // The background is opaque: UI blending squares alpha on a transparent target, which would fade glows and shadows.
    public static class AutoUiPreview
    {
        // Same backdrop as the composed package's preview.png.
        public static readonly Color DefaultBackground = new Color32(40, 47, 60, 255);

        // -batchmode -executeMethod AutoUI.Editor.AutoUiPreview.RenderFromCommandLine -autoUiPrefab <Assets/...prefab> -autoUiOut <png>
        public static void RenderFromCommandLine()
        {
            try
            {
                Render(Argument("-autoUiPrefab"), Argument("-autoUiOut"));
                EditorApplication.Exit(0);
            }
            catch (Exception exception)
            {
                Debug.LogException(exception);
                EditorApplication.Exit(1);
            }
        }

        public static void Render(string prefabPath, string output) => Render(prefabPath, output, DefaultBackground);

        public static void Render(string prefabPath, string output, Color background)
        {
            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(prefabPath);
            if (prefab == null || !(prefab.transform is RectTransform rect)) throw new InvalidOperationException("不是 UI Prefab：" + prefabPath);
            var width = Mathf.RoundToInt(rect.rect.width);
            var height = Mathf.RoundToInt(rect.rect.height);
            if (width <= 0 || height <= 0 || width > 8192 || height > 8192) throw new InvalidOperationException("Prefab 根节点尺寸无效：" + prefabPath);
            var cameraObject = new GameObject("AutoUiPreviewCamera", typeof(Camera));
            var canvasObject = new GameObject("AutoUiPreviewCanvas", typeof(RectTransform), typeof(Canvas));
            var texture = new RenderTexture(width, height, 24, RenderTextureFormat.ARGB32);
            var pixels = new Texture2D(width, height, TextureFormat.RGBA32, false);
            var previous = RenderTexture.active;
            try
            {
                var camera = cameraObject.GetComponent<Camera>();
                camera.transform.position = new Vector3(0, 0, -10);
                camera.orthographic = true;
                camera.orthographicSize = height / 2f;
                camera.aspect = (float)width / height;
                camera.clearFlags = CameraClearFlags.SolidColor;
                camera.backgroundColor = background;
                var canvas = canvasObject.GetComponent<Canvas>();
                canvas.renderMode = RenderMode.WorldSpace;
                canvas.worldCamera = camera;
                ((RectTransform)canvas.transform).sizeDelta = new Vector2(width, height);
                var instance = (GameObject)PrefabUtility.InstantiatePrefab(prefab, canvas.transform);
                var instanceRect = (RectTransform)instance.transform;
                instanceRect.anchorMin = instanceRect.anchorMax = instanceRect.pivot = new Vector2(0.5f, 0.5f);
                instanceRect.anchoredPosition = Vector2.zero;
                texture.Create();
                camera.targetTexture = texture;
                Canvas.ForceUpdateCanvases();
                camera.Render();
                RenderTexture.active = texture;
                pixels.ReadPixels(new Rect(0, 0, width, height), 0, 0);
                pixels.Apply();
                Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(output)));
                File.WriteAllBytes(output, pixels.EncodeToPNG());
                Debug.Log($"AUTO_UI_PREVIEW: {prefabPath} → {output}");
            }
            finally
            {
                RenderTexture.active = previous;
                texture.Release();
                Object.DestroyImmediate(pixels);
                Object.DestroyImmediate(texture);
                Object.DestroyImmediate(canvasObject);
                Object.DestroyImmediate(cameraObject);
            }
        }

        private static string Argument(string name)
        {
            var args = Environment.GetCommandLineArgs();
            var index = Array.IndexOf(args, name);
            if (index < 0 || index + 1 >= args.Length) throw new ArgumentException("缺少参数 " + name);
            return args[index + 1];
        }
    }
}
