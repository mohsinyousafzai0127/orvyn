// Orvyn Game Kit: a coloured floor tile for Match the Colour. Wrong-coloured tiles vanish at the end of a round.
using UnityEngine;

namespace Orvyn.GameKit
{
    public class OrvynColorTile : MonoBehaviour
    {
        public int colourIndex;

        public void Show(bool visible)
        {
            Renderer look = GetComponent<Renderer>();
            Collider solid = GetComponent<Collider>();
            if (look != null) look.enabled = visible;
            if (solid != null) solid.enabled = visible;   // no collider: the player falls through
        }
    }
}
