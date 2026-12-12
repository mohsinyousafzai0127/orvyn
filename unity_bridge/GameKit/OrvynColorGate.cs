// Orvyn Game Kit: a coloured gate. It is solid, except for a player of the SAME colour.
using UnityEngine;

namespace Orvyn.GameKit
{
    public class OrvynColorGate : MonoBehaviour
    {
        public int colourIndex;
        Collider gate;
        Renderer look;
        bool open;
        bool first = true;

        void Start()
        {
            gate = GetComponent<Collider>();
            look = GetComponent<Renderer>();
        }

        void Update()
        {
            OrvynPlayer player = OrvynPlayer.Instance;
            OrvynGameManager game = OrvynGameManager.Instance;
            if (player == null || game == null || gate == null) return;
            bool match = player.colourIndex == colourIndex;
            if (match == open && !first) return;
            first = false;
            open = match;
            Physics.IgnoreCollision(player.GetComponent<CharacterController>(), gate, open);   // walk through only when matching
            if (look != null)
            {
                Color colour = game.ColourOf(colourIndex);
                if (open) colour = Color.Lerp(colour, Color.white, 0.6f);   // a pale gate is an open gate
                Material material = look.material;
                if (material.HasProperty("_BaseColor")) material.SetColor("_BaseColor", colour);
                if (material.HasProperty("_Color")) material.SetColor("_Color", colour);
            }
        }

    }
}
