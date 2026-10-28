using System;
using System.IO;
using AutoUI.Editor;
using Newtonsoft.Json;
using UnityEditor;
using UnityEngine;

public static class RenderValidation
{
    public static void Run()
    {
        try
        {
            var repo = Path.GetFullPath(Path.Combine(Application.dataPath, "../../.."));
            Render(Path.Combine(repo, ".work/fixture_export/layout.json"), Path.Combine(repo, "output/unity-fixture.png"));
            Render(Path.Combine(repo, "output/background_top960_v2/layout.json"), Path.Combine(repo, "output/unity-background-v2.png"));
            Debug.Log("AUTO_UI_RENDER_PASSED");
            EditorApplication.Exit(0);
        }
        catch (Exception exception) { Debug.LogException(exception); EditorApplication.Exit(1); }
    }

    private static void Render(string manifest, string output)
    {
        var data = JsonConvert.DeserializeObject<LayoutDocument>(File.ReadAllText(manifest));
        var prefab = AutoUiImporter.Import(manifest, acceptReview: true);
        var cameraGo = new GameObject("ValidationCamera", typeof(Camera));
        var camera = cameraGo.GetComponent<Camera>();
        camera.transform.position = new Vector3(0, 0, -10);
        camera.orthographic = true;
        camera.orthographicSize = data.height / 2f;
        camera.aspect = (float)data.width / data.height;
        camera.clearFlags = CameraClearFlags.SolidColor;
        camera.backgroundColor = Color.clear;
        var canvasGo = new GameObject("ValidationCanvas", typeof(RectTransform), typeof(Canvas));
        var canvas = canvasGo.GetComponent<Canvas>();
        canvas.renderMode = RenderMode.WorldSpace;
        canvas.worldCamera = camera;
        ((RectTransform)canvas.transform).sizeDelta = new Vector2(data.width, data.height);
        var instance = (GameObject)PrefabUtility.InstantiatePrefab(prefab, canvas.transform);
        var renderTexture = new RenderTexture(data.width, data.height, 24, RenderTextureFormat.ARGB32);
        renderTexture.Create();
        camera.targetTexture = renderTexture;
        Canvas.ForceUpdateCanvases();
        camera.Render();
        var previous = RenderTexture.active;
        RenderTexture.active = renderTexture;
        var pixels = new Texture2D(data.width, data.height, TextureFormat.RGBA32, false);
        pixels.ReadPixels(new Rect(0, 0, data.width, data.height), 0, 0);
        pixels.Apply();
        File.WriteAllBytes(output, pixels.EncodeToPNG());
        RenderTexture.active = previous;
        camera.targetTexture = null;
        renderTexture.Release();
        UnityEngine.Object.DestroyImmediate(pixels);
        UnityEngine.Object.DestroyImmediate(renderTexture);
        UnityEngine.Object.DestroyImmediate(canvasGo);
        UnityEngine.Object.DestroyImmediate(cameraGo);
    }
}
