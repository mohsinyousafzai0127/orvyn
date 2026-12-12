// Orvyn Game Kit: a spinning coin. Touch it to score.
using UnityEngine;

namespace Orvyn.GameKit
{
    public class OrvynCoin : MonoBehaviour
    {
        public float spinSpeed = 120f;

        void Update() => transform.Rotate(0, spinSpeed * Time.deltaTime, 0, Space.World);

        void OnTriggerEnter(Collider other)
        {
            if (other.GetComponent<OrvynPlayer>() == null) return;
            if (OrvynGameManager.Instance != null) OrvynGameManager.Instance.AddCoin();
            gameObject.SetActive(false);
        }
    }
}
