using System;
using System.IO;
using System.Linq;
using AutoUI;
using AutoUI.Editor;
using Newtonsoft.Json;
using UnityEditor;
using UnityEngine;
using UnityEngine.UI;

public static class PipelineValidation
{
    private static void Check(bool condition, string message)
    {
        if (!condition) throw new Exception(message);
    }

    public static void Run()
    {
        try
        {
            var repo = Path.GetFullPath(Path.Combine(Application.dataPath, "../../.."));
            var fixture = Path.Combine(repo, ".work/fixture_export/layout.json");
            var prefab = AutoUiImporter.Import(fixture);
            var path = AssetDatabase.GetAssetPath(prefab);
            var view = prefab.GetComponent<AutoUiView>();
            Check(view.Bindings.Length == 4, "Fixture node count");
            var red = view.Find("l_30");
            var green = view.Find("l_40");
            Check(red.parent == view.Find("l_20"), "Parent group");
            Check(red.rect.size == new Vector2(50, 40), "Sprite dimensions");
            var redCorners = new Vector3[4];
            red.GetWorldCorners(redCorners);
            Check(Vector3.Distance(redCorners[1], new Vector3(-70, 90, 0)) < 0.01f, "Canvas top-left conversion");
            Check(green.GetSiblingIndex() > red.GetSiblingIndex(), "Front-to-back hierarchy");
            var border = red.GetComponent<Image>().sprite.border;
            Check(border == new Vector4(3, 6, 5, 4), "Nine-slice edge conversion");
            Check(!red.GetComponent<Image>().raycastTarget, "Decorative raycast");
            Check(view.Find("l_20").GetComponent<Button>() != null, "Button override");
            Check(view.Find("l_20").GetComponent<Button>().targetGraphic == view.Find("l_20").GetComponent<Image>(), "Full group button hit area");
            var spritePath = AssetDatabase.GetAssetPath(red.GetComponent<Image>().sprite);
            var spriteGuid = AssetDatabase.AssetPathToGUID(spritePath);
            AssetDatabase.TryGetGUIDAndLocalFileIdentifier(red.gameObject, out string nodeGuid, out long nodeFileId);
            var document = JsonConvert.DeserializeObject<LayoutDocument>(File.ReadAllText(fixture));
            document.nodes.Single(n => n.id == "l_30").sourceName = "renamed artist layer";
            var renamed = Path.Combine(Path.GetDirectoryName(fixture), "renamed.json");
            File.WriteAllText(renamed, JsonConvert.SerializeObject(document));
            prefab = AutoUiImporter.Import(renamed);
            view = prefab.GetComponent<AutoUiView>();
            Check(view.Find("l_30").GetComponent<Image>().sprite != null, "Sprite retained");
            Check(AssetDatabase.AssetPathToGUID(spritePath) == spriteGuid, "Stable sprite GUID");
            AssetDatabase.TryGetGUIDAndLocalFileIdentifier(view.Find("l_30").gameObject, out string newGuid, out long newFileId);
            Check(newGuid == nodeGuid && newFileId == nodeFileId, "Stable Prefab local file ID");
            document.reviewRequired = true;
            File.WriteAllText(renamed, JsonConvert.SerializeObject(document));
            var refused = false;
            try { AutoUiImporter.Import(renamed); }
            catch (InvalidOperationException) { refused = true; }
            Check(refused, "Review-required package blocked by default");
            document.reviewRequired = false;
            document.nodes.Single(n => n.id == "l_30").asset = "sprites/../../secret.png";
            File.WriteAllText(renamed, JsonConvert.SerializeObject(document));
            refused = false;
            try { AutoUiImporter.Import(renamed); }
            catch (InvalidDataException) { refused = true; }
            Check(refused, "Path traversal refused before mutation");
            var reuseA = AutoUiImporter.Import(Path.Combine(repo, ".work/reuse_a_export/layout.json"), "Assets/AutoUI/ReuseTest");
            var reuseViewA = reuseA.GetComponent<AutoUiView>();
            var firstSprite = reuseViewA.Find("l_20").GetComponent<Image>().sprite;
            Check(firstSprite == reuseViewA.Find("l_30").GetComponent<Image>().sprite, "Same pixels share one Sprite");
            Check(firstSprite != reuseViewA.Find("l_40").GetComponent<Image>().sprite, "Different borders have distinct variants");
            Check(firstSprite.texture == reuseViewA.Find("l_40").GetComponent<Image>().sprite.texture, "Border variants share same texture");
            Check(firstSprite.border == new Vector4(1, 2, 1, 2), "Shared border retained");
            Check(reuseViewA.Find("l_40").GetComponent<Image>().sprite.border == Vector4.zero, "Variant border retained");
            var reuseB = AutoUiImporter.Import(Path.Combine(repo, ".work/reuse_b_export/layout.json"), "Assets/AutoUI/ReuseTest");
            Check(firstSprite == reuseB.GetComponent<AutoUiView>().Find("l_20").GetComponent<Image>().sprite, "Different PSDs reuse common asset");
            var real = Path.Combine(repo, "output/background_top960_v2/layout.json");
            if (File.Exists(real))
            {
                var result = AutoUiImporter.Import(real, acceptReview: true);
                var data = JsonConvert.DeserializeObject<LayoutDocument>(File.ReadAllText(real));
                Check(result.GetComponent<AutoUiView>().Bindings.Length == data.nodes.Length, "Real PSD node count");
                var expected = data.nodes.Count(n => !string.IsNullOrEmpty(n.asset));
                Check(result.GetComponentsInChildren<Image>(true).Length == expected, "Real PSD image count");
                foreach (var id in new[] { "l_291", "l_292", "l_293" })
                    Check(data.nodes.Single(n => n.id == id).kind == "group" && result.GetComponent<AutoUiView>().Find(id).childCount > 0, "Smart object expanded: " + id);
                File.WriteAllText(Path.Combine(repo, "output/unity-validation.json"), JsonConvert.SerializeObject(new
                {
                    passed = true, fixtureNodes = 4, realNodes = data.nodes.Length, realSprites = expected,
                    prefabPath = AssetDatabase.GetAssetPath(result), stableSpriteGuid = true, stablePrefabFileId = true,
                    sharedSprites = true, sharedAcrossDocuments = true, borderVariants = true,
                    uniqueSprites = result.GetComponentsInChildren<Image>(true).Select(image => image.sprite).Distinct().Count()
                }, Formatting.Indented));
            }
            Debug.Log("AUTO_UI_VALIDATION_PASSED");
            EditorApplication.Exit(0);
        }
        catch (Exception exception)
        {
            Debug.LogException(exception);
            EditorApplication.Exit(1);
        }
    }
}
