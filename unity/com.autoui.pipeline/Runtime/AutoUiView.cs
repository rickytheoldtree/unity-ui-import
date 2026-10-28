using System;
using UnityEngine;

namespace AutoUI
{
    [Serializable]
    public sealed class AutoUiBinding
    {
        public string id;
        public string sourceName;
        public string name;
        public RectTransform target;
    }

    // 业务层通过稳定 ID 查找节点，避免依赖美术名字。
    public sealed class AutoUiView : MonoBehaviour
    {
        [SerializeField] private string documentId;
        [SerializeField] private AutoUiBinding[] bindings = Array.Empty<AutoUiBinding>();

        public string DocumentId => documentId;
        public AutoUiBinding[] Bindings => bindings;

        public RectTransform Find(string id)
        {
            foreach (var binding in bindings)
                if (binding.id == id) return binding.target;
            RectTransform named = null;
            foreach (var binding in bindings)
            {
                if (string.IsNullOrEmpty(binding.name) || binding.name != id) continue;
                if (named != null) return null;
                named = binding.target;
            }
            return named;
        }

        public void SetGeneratedData(string id, AutoUiBinding[] elements)
        {
            documentId = id;
            bindings = elements;
        }
    }
}
