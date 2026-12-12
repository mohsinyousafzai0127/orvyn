// Orvyn Game Kit: stepping on a colour pad gives the player that colour.
using UnityEngine;

namespace Orvyn.GameKit
{
    public class OrvynColorPad : MonoBehaviour
    {
        public int colourIndex;

        void OnTriggerEnter(Collider other)
        {
            OrvynPlayer player = other.GetComponent<OrvynPlayer>();
            if (player == null) return;
            player.SetColour(colourIndex);
            if (OrvynGameManager.Instance != null)
                OrvynGameManager.Instance.Flash("You are " + OrvynGameManager.Instance.NameOf(colourIndex) + " now");
        }
    }
}
