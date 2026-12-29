// Temporary helper of the unity-ui-import skill: copy to Assets/Editor, use, then delete it together with its .meta.
// Needs only UnityEngine.UI. Every entry point works in batch mode:
//   -executeMethod UiProbe.Dump   -uiPrefab "<a.prefab;b.prefab>" -uiOut "<file.txt>" [-uiCanvas 1080x1920]
//   -executeMethod UiProbe.Render -uiPrefab "<a.prefab>"          -uiOut "<file.png>" [-uiCanvas 1080x1920]
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using UnityEditor;
using UnityEngine;
using UnityEngine.UI;
using Object = UnityEngine.Object;

public static class UiProbe
{
    // ---- For the page's own temporary script ----

    // Puts a node where the design shows it and keeps its anchors, pivot and scale.
    // x, y: top-left corner of the node, measured from the top-left corner of the frame, y down, in the frame's units.
    public static void Place(RectTransform node, RectTransform frame, float x, float y, float width, float height)
    {
        var depth = node.localPosition.z;
        var area = frame.rect;
        var center = frame.TransformPoint(new Vector3(area.xMin + x + width / 2, area.yMax - y - height / 2));
        node.SetSizeWithCurrentAnchors(RectTransform.Axis.Horizontal, frame.TransformVector(width, 0, 0).magnitude / node.TransformVector(1, 0, 0).magnitude);
        node.SetSizeWithCurrentAnchors(RectTransform.Axis.Vertical, frame.TransformVector(0, height, 0).magnitude / node.TransformVector(0, 1, 0).magnitude);
        node.position += center - node.TransformPoint(node.rect.center);
        node.localPosition = new Vector3(node.localPosition.x, node.localPosition.y, depth);
    }

    // Renders a prefab. prepare may fill in a state (icons, texts, active objects) before the picture is taken.
    public static void RenderPrefab(string prefabPath, string output, Vector2Int size, Action<GameObject> prepare = null)
    {
        var cameraObject = new GameObject("UiProbeCamera", typeof(Camera));
        GameObject canvasObject = null;
        RenderTexture texture = null;
        Texture2D pixels = null;
        try
        {
            var canvas = Open(prefabPath, ref size, out var instance);
            canvasObject = canvas.gameObject;
            prepare?.Invoke(instance);
            var camera = cameraObject.GetComponent<Camera>();
            camera.transform.position = new Vector3(0, 0, -10);
            camera.orthographic = true;
            camera.orthographicSize = size.y / 2f;
            camera.aspect = (float)size.x / size.y;
            camera.clearFlags = CameraClearFlags.SolidColor;
            // Opaque: UI blending squares alpha on a transparent target, which would fade glows and shadows.
            camera.backgroundColor = new Color32(40, 47, 60, 255);
            canvas.worldCamera = camera;
            texture = new RenderTexture(size.x, size.y, 24, RenderTextureFormat.ARGB32);
            camera.targetTexture = texture;
            Canvas.ForceUpdateCanvases();
            camera.Render();
            var previous = RenderTexture.active;
            RenderTexture.active = texture;
            pixels = new Texture2D(size.x, size.y, TextureFormat.RGBA32, false);
            pixels.ReadPixels(new Rect(0, 0, size.x, size.y), 0, 0);
            RenderTexture.active = previous;
            Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(output)));
            File.WriteAllBytes(output, pixels.EncodeToPNG());
        }
        finally
        {
            Object.DestroyImmediate(cameraObject);
            if (canvasObject) Object.DestroyImmediate(canvasObject);
            if (texture) Object.DestroyImmediate(texture);
            if (pixels) Object.DestroyImmediate(pixels);
        }
    }

    // ---- Command line ----

    public static void Render() => Run(() => RenderPrefab(Argument("-uiPrefab"), Argument("-uiOut"), CanvasSize()));

    public static void Dump() => Run(() =>
    {
        var text = new StringBuilder("Each line: node  [x,y width×height] (canvas pixels, origin at the top left)  anchor pivot pos size scale; (-) means inactive.\n");
        foreach (var path in Argument("-uiPrefab").Split(new[] { ';' }, StringSplitOptions.RemoveEmptyEntries))
        {
            var size = CanvasSize();
            var canvas = Open(path, ref size, out var instance);
            try
            {
                text.Append($"\n== {path}  canvas {size.x}×{size.y}\n");
                Walk(instance.transform, 0, (RectTransform)canvas.transform, instance.transform, text);
            }
            finally
            {
                Object.DestroyImmediate(canvas.gameObject);
            }
        }
        File.WriteAllText(Argument("-uiOut"), text.ToString(), new UTF8Encoding(false));
    });

    private static void Run(Action work)
    {
        try
        {
            work();
            if (Application.isBatchMode) EditorApplication.Exit(0);
        }
        catch (Exception exception)
        {
            Debug.LogException(exception);
            if (Application.isBatchMode) EditorApplication.Exit(1);
        }
    }

    private static string Argument(string name, string fallback = null)
    {
        var args = Environment.GetCommandLineArgs();
        var index = Array.IndexOf(args, name);
        if (index >= 0 && index + 1 < args.Length) return args[index + 1];
        return fallback ?? throw new ArgumentException("Missing argument " + name);
    }

    private static Vector2Int CanvasSize()
    {
        var parts = Argument("-uiCanvas", "0x0").Split('x');
        return new Vector2Int(int.Parse(parts[0]), int.Parse(parts[1]));
    }

    // The prefab on a canvas of the given size; without one the prefab's own size is used.
    private static Canvas Open(string path, ref Vector2Int size, out GameObject instance)
    {
        var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(path);
        if (prefab == null || !(prefab.transform is RectTransform source)) throw new InvalidOperationException("Not a UI prefab: " + path);
        if (size.x <= 0) size = new Vector2Int(Mathf.RoundToInt(source.rect.width), Mathf.RoundToInt(source.rect.height));
        if (size.x <= 0 || size.y <= 0 || size.x > 8192 || size.y > 8192) throw new InvalidOperationException("The root has no fixed size; set the canvas with -uiCanvas: " + path);
        var canvas = new GameObject("UiProbeCanvas", typeof(RectTransform), typeof(Canvas)).GetComponent<Canvas>();
        canvas.renderMode = RenderMode.WorldSpace;
        ((RectTransform)canvas.transform).sizeDelta = size;
        instance = (GameObject)PrefabUtility.InstantiatePrefab(prefab, canvas.transform);
        var root = (RectTransform)instance.transform;
        // A stretched root fills the canvas as in the game; a fixed one is centred.
        if (root.anchorMin != root.anchorMax) root.offsetMin = root.offsetMax = Vector2.zero;
        else
        {
            root.anchorMin = root.anchorMax = root.pivot = new Vector2(0.5f, 0.5f);
            root.anchoredPosition = Vector2.zero;
        }
        Canvas.ForceUpdateCanvases();
        return canvas;
    }

    private static void Walk(Transform transform, int level, RectTransform canvas, Transform root, StringBuilder text)
    {
        var indent = new string(' ', level * 2);
        text.Append(indent).Append(transform.name);
        if (!transform.gameObject.activeSelf) text.Append(" (-)");
        if (transform is RectTransform rect)
        {
            var corners = new Vector3[4];
            rect.GetWorldCorners(corners);
            Vector2 min = canvas.InverseTransformPoint(corners[0]), max = canvas.InverseTransformPoint(corners[2]), size = canvas.rect.size;
            text.Append($"  [{min.x + size.x / 2:0.#},{size.y / 2 - max.y:0.#} {max.x - min.x:0.#}×{max.y - min.y:0.#}]");
            text.Append(rect.anchorMin == rect.anchorMax ? $"  anchor{Vec(rect.anchorMin)}" : $"  anchor{Vec(rect.anchorMin)}-{Vec(rect.anchorMax)}");
            text.Append($" pivot{Vec(rect.pivot)} pos{Vec(rect.anchoredPosition)} size{Vec(rect.sizeDelta)}");
            if (rect.localScale != Vector3.one) text.Append($" scale{Vec(rect.localScale)}");
            if (rect.localEulerAngles != Vector3.zero) text.Append($" rotation {rect.localEulerAngles.z:0.##}");
        }
        if (transform != root && PrefabUtility.IsAnyPrefabInstanceRoot(transform.gameObject))
            text.Append("  prefab " + AssetDatabase.GetAssetPath(PrefabUtility.GetCorrespondingObjectFromSource(transform.gameObject)));
        text.Append('\n');
        foreach (var component in transform.GetComponents<Component>())
        {
            if (component is Transform || component is CanvasRenderer) continue;
            text.Append(indent).Append("  · ").Append(component == null ? "missing script" : component.GetType().Name);
            if (component is Image image)
                text.Append($"  {Reference(image.sprite, root)}  {image.type}  #{ColorUtility.ToHtmlStringRGBA(image.color)}{(image.raycastTarget ? "  raycast" : "")}");
            else if (component != null) text.Append("  " + string.Join("  ", Settings(component, root)));
            text.Append('\n');
        }
        foreach (Transform child in transform) Walk(child, level + 1, canvas, root, text);
    }

    // TextMeshPro serializes dozens of fields; these are the ones a layout or restyle needs.
    private static readonly HashSet<string> TextFields = new HashSet<string>
    {
        "m_text", "m_fontAsset", "m_sharedMaterial", "m_fontSize", "m_fontColor", "m_fontStyle", "m_HorizontalAlignment", "m_VerticalAlignment",
        "m_enableAutoSizing", "m_fontSizeMin", "m_fontSizeMax", "m_characterSpacing", "m_lineSpacing", "m_enableWordWrapping", "m_TextWrappingMode", "m_margin"
    };

    // Serialized settings of a script, text or layout component: values that differ from zero, and every object reference.
    private static IEnumerable<string> Settings(Component component, Transform root)
    {
        var source = new SerializedObject(component);
        var property = source.GetIterator();
        var isText = source.FindProperty("m_fontAsset") != null;
        var enter = true;
        for (var count = 0; count < 60 && property.NextVisible(enter);)
        {
            enter = property.propertyType == SerializedPropertyType.Generic && !isText;
            if (isText && !TextFields.Contains(property.name)) continue;
            string value = null;
            switch (property.propertyType)
            {
                case SerializedPropertyType.ObjectReference:
                    if (property.name != "m_Script") value = Reference(property.objectReferenceValue, root);
                    break;
                case SerializedPropertyType.Integer: value = property.intValue == 0 ? null : property.intValue.ToString(); break;
                case SerializedPropertyType.Boolean: value = property.boolValue ? "true" : null; break;
                case SerializedPropertyType.Float: value = property.floatValue == 0 ? null : property.floatValue.ToString("0.###"); break;
                case SerializedPropertyType.String: value = string.IsNullOrEmpty(property.stringValue) ? null : "\"" + property.stringValue.Replace("\n", "\\n") + "\""; break;
                case SerializedPropertyType.Enum: value = property.enumValueIndex >= 0 && property.enumValueIndex < property.enumNames.Length ? property.enumNames[property.enumValueIndex] : property.intValue.ToString(); break;
                case SerializedPropertyType.Color: value = "#" + ColorUtility.ToHtmlStringRGBA(property.colorValue); break;
                case SerializedPropertyType.Vector2: value = Vec(property.vector2Value); break;
            }
            if (value == null) continue;
            count++;
            yield return property.propertyPath + "=" + value;
        }
    }

    private static string Vec(Vector2 value) => $"({value.x:0.##},{value.y:0.##})";

    // Assets as project paths; objects of the same prefab as hierarchy paths.
    private static string Reference(Object value, Transform root)
    {
        if (value == null) return "none";
        var asset = AssetDatabase.GetAssetPath(value);
        if (!string.IsNullOrEmpty(asset)) return asset;
        var transform = value is Component component ? component.transform : (value as GameObject)?.transform;
        if (transform == null) return value.name;
        var path = transform.name;
        for (var parent = transform.parent; transform != root && parent != null && parent != root; parent = parent.parent) path = parent.name + "/" + path;
        return path + (value is Component ? ":" + value.GetType().Name : "");
    }
}
