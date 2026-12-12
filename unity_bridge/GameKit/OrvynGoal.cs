// Orvyn Game Kit: the finish. Reaching it wins the game (in collect mode only after enough coins).
using UnityEngine;

namespace Orvyn.GameKit
{
    public class OrvynGoal : MonoBehaviour
    {
        void OnTriggerEnter(Collider other)
        {
            if (other.GetComponent<OrvynPlayer>() == null) return;
            if (OrvynGameManager.Instance != null) OrvynGameManager.Instance.ReachedGoal();
        }
    }
}
