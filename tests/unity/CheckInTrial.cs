using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using AutoUI;
using AutoUI.Editor;
using Newtonsoft.Json;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.UI;

public static class CheckInTrial
{
    private sealed class Job
    {
        public string sourceManifest;
        public string refinedManifest;
        public string outputDirectory;
    }

    public static void Baseline() => Run(false);
    public static void Final() => Run(true);

    private static void Check(bool passed, string message)
    {
        if (!passed) throw new Exception(message);
    }

    private static async void Run(bool refined)
    {
        Job job = null;
        try
        {
            var repo = Path.GetFullPath(Path.Combine(Application.dataPath, "../../.."));
            job = JsonConvert.DeserializeObject<Job>(File.ReadAllText(Path.Combine(repo, ".work/checkin-trial.json")));
            Directory.CreateDirectory(job.outputDirectory);
            File.WriteAllText(Path.Combine(job.outputDirectory, refined ? "unity-prepared.json" : "unity-baseline.json"), "{\"passed\":false,\"status\":\"running\"}");
            var manifest = refined ? job.refinedManifest : job.sourceManifest;
            var data = JsonConvert.DeserializeObject<LayoutDocument>(File.ReadAllText(manifest));
            var prefab = AutoUiImporter.Import(manifest, refined ? "Assets/CheckInTrial/Prepared" : "Assets/CheckInTrial/Baseline", true);
            var view = prefab.GetComponent<AutoUiView>();
            Check(view.Bindings.Length == data.nodes.Length, "All exported nodes imported");
            if (refined)
            {
                var close = view.Find("l_1949");
                Check(close.GetComponent<Button>() != null, "Close button created");
                Check(close.rect.width < 200 && close.rect.height < 200, "Close hit area fitted");
                Check(view.Find("l_1465").GetComponent<Button>() != null, "Claim button created");
                Check(view.Find("l_1495").GetComponent<Button>() != null, "Double reward button created");
                Check(view.Find("l_1349") == null && view.Find("l_1347") != null, "Reference scene removed, dim retained");
                Check(close.name == "CloseButton", "Readable semantic name");
                Check(view.Find("CloseButton") == close, "Semantic alias binding lookup");
                Check(view.Find("Backdrop").GetComponent<Image>().raycastTarget, "Modal backdrop blocks input");
                var clickCount = 0;
                foreach (var id in new[] { "l_1949", "l_1465", "l_1495" })
                {
                    var button = view.Find(id).GetComponent<Button>();
                    button.onClick.AddListener(() => clickCount++);
                    button.onClick.Invoke();
                }
                Check(clickCount == 3, "Buttons can bind independent callbacks");
                await RenderAndSave(prefab, data, job.outputDirectory);
            }
            Directory.CreateDirectory(job.outputDirectory);
            File.WriteAllText(Path.Combine(job.outputDirectory, refined ? "unity-prepared.json" : "unity-baseline.json"),
                JsonConvert.SerializeObject(new
                {
                    passed = true, nodes = view.Bindings.Length,
                    images = prefab.GetComponentsInChildren<Image>(true).Length,
                    buttons = prefab.GetComponentsInChildren<Button>(true).Length,
                    uniqueTextures = prefab.GetComponentsInChildren<Image>(true).Where(x => x.sprite != null).Select(x => x.sprite.texture).Distinct().Count(),
                    prefabPath = AssetDatabase.GetAssetPath(prefab)
                }, Formatting.Indented));
            Debug.Log(refined ? "CHECKIN_PREPARED_PASSED" : "CHECKIN_BASELINE_PASSED");
            EditorApplication.Exit(0);
        }
        catch (Exception exception)
        {
            if (job != null) File.WriteAllText(Path.Combine(job.outputDirectory, refined ? "unity-prepared.json" : "unity-baseline.json"),
                JsonConvert.SerializeObject(new { passed = false, error = exception.Message }));
            Debug.LogException(exception);
            EditorApplication.Exit(1);
        }
    }

    private static async Task RenderAndSave(GameObject prefab, LayoutDocument data, string output)
    {
        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        var camera = new GameObject("PreviewCamera", typeof(Camera)).GetComponent<Camera>();
        camera.transform.position = new Vector3(0, 0, -10);
        camera.orthographic = true;
        camera.orthographicSize = data.height / 2f;
        camera.aspect = (float)data.width / data.height;
        camera.clearFlags = CameraClearFlags.SolidColor;
        camera.backgroundColor = new Color(40 / 255f, 47 / 255f, 60 / 255f, 1);
        var canvasGo = new GameObject("CheckInCanvas", typeof(RectTransform), typeof(Canvas), typeof(GraphicRaycaster), typeof(CanvasScaler));
        var canvas = canvasGo.GetComponent<Canvas>();
        canvas.renderMode = RenderMode.WorldSpace;
        canvas.worldCamera = camera;
        ((RectTransform)canvas.transform).sizeDelta = new Vector2(data.width, data.height);
        var instance = (GameObject)PrefabUtility.InstantiatePrefab(prefab, canvas.transform);
        var view = instance.GetComponent<AutoUiView>();
        var eventSystem = new GameObject("EventSystem", typeof(EventSystem), typeof(StandaloneInputModule)).GetComponent<EventSystem>();
        var texture = new RenderTexture(data.width, data.height, 24, RenderTextureFormat.ARGB32);
        texture.Create();
        camera.targetTexture = texture;
        Canvas.ForceUpdateCanvases();
        camera.Render();
        ValidatePointerClicks(view, eventSystem, camera);
        var previous = RenderTexture.active;
        RenderTexture.active = texture;
        var pixels = new Texture2D(data.width, data.height, TextureFormat.RGBA32, false);
        pixels.ReadPixels(new Rect(0, 0, data.width, data.height), 0, 0);
        pixels.Apply();
        Directory.CreateDirectory(output);
        File.WriteAllBytes(Path.Combine(output, "unity-preview.png"), pixels.EncodeToPNG());
        RenderTexture.active = previous;
        camera.targetTexture = null;
        texture.Release();
        UnityEngine.Object.DestroyImmediate(texture);
        UnityEngine.Object.DestroyImmediate(pixels);
        UnityEngine.Object.DestroyImmediate(canvasGo);
        UnityEngine.Object.DestroyImmediate(eventSystem.gameObject);
        var preview = AutoUiWindow.CreatePreview(prefab);
        view = preview.GetComponentInChildren<AutoUiView>();
        Check(UnityEngine.Object.FindObjectOfType<EventSystem>() != null, "Preview creates EventSystem");
        await NextEditorFrame();
        await NextEditorFrame();
        Canvas.ForceUpdateCanvases();
        foreach (var name in new[] { "ClaimButton", "ClaimDoubleButton", "CloseButton" })
        {
            var target = view.Find(name);
            var point = RectTransformUtility.WorldToScreenPoint(null, target.position);
            Check(point.x >= 0 && point.x <= Screen.width && point.y >= 0 && point.y <= Screen.height, "Preview fits current GameView: " + name);
        }
        EditorSceneManager.SaveScene(scene, "Assets/CheckInTrial/CheckInPreview.unity");
    }

    private static void ValidatePointerClicks(AutoUiView view, EventSystem eventSystem, Camera camera)
    {
        var clicks = 0;
        foreach (var name in new[] { "ClaimButton", "ClaimDoubleButton", "CloseButton" })
        {
            var target = view.Find(name);
            target.GetComponent<Button>().onClick.AddListener(() => clicks++);
            var pointer = new PointerEventData(eventSystem) { position = RectTransformUtility.WorldToScreenPoint(camera, target.position), button = PointerEventData.InputButton.Left };
            var results = new List<RaycastResult>();
            // 编辑模式不会注册全局 RaycasterManager，直接验证实际 GraphicRaycaster。
            view.GetComponentInParent<GraphicRaycaster>().Raycast(pointer, results);
            Debug.Log("CHECKIN_POINTER: " + name + " " + pointer.position + " depth=" + target.GetComponent<Image>().depth + " hits=" + string.Join(",", results.Select(result => result.gameObject.name)));
            Check(results.Count > 0 && results[0].gameObject.GetComponent<Button>() == target.GetComponent<Button>(), "Pointer hit area: " + name);
            ExecuteEvents.Execute(results[0].gameObject, pointer, ExecuteEvents.pointerClickHandler);
        }
        Check(clicks == 3, "Pointer clicks invoke three independent callbacks");
    }

    private static Task NextEditorFrame()
    {
        var completion = new TaskCompletionSource<bool>();
        EditorApplication.delayCall += () => completion.SetResult(true);
        return completion.Task;
    }
}
