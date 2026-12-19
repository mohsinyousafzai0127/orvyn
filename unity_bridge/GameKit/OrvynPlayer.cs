// Orvyn Game Kit: the player. WASD/arrows move, Space jumps, number keys change colour.
using UnityEngine;

namespace Orvyn.GameKit
{
    [RequireComponent(typeof(CharacterController))]
    public class OrvynPlayer : MonoBehaviour
    {
        public float speed = 6f;
        public float jumpHeight = 1.4f;
        public float gravity = -20f;
        public int colourIndex;
        public Renderer colourTarget;   // shows the player's colour; empty = the player itself (set by place_model)

        public static OrvynPlayer Instance { get; private set; }
        CharacterController controller;
        Renderer body;
        Vector3 spawn;
        int startColour;
        float verticalSpeed;
        float frozenUntil;

        void Awake()
        {
            Instance = this;
            controller = GetComponent<CharacterController>();
            body = colourTarget != null ? colourTarget : GetComponentInChildren<Renderer>();
            spawn = transform.position;
            startColour = colourIndex;
        }

        void Start() => ApplyColour();

        void Update()
        {
            OrvynGameManager game = OrvynGameManager.Instance;
            if (game != null && game.Finished) return;
            if (Time.time < frozenUntil) return;

            int number = OrvynInput.NumberPressed();
            if (number > 0 && game != null && game.numberKeysChangeColour && number <= game.palette.Length)
                SetColour(number - 1);

            Vector2 input = OrvynInput.Move();
            Vector3 move = new Vector3(input.x, 0, input.y);
            if (move.sqrMagnitude > 1) move.Normalize();
            if (controller.isGrounded)
            {
                verticalSpeed = -1f;   // keeps the player pressed onto the floor
                if (OrvynInput.JumpPressed()) verticalSpeed = Mathf.Sqrt(-2f * gravity * jumpHeight);
            }
            verticalSpeed += gravity * Time.deltaTime;
            controller.Move((move * speed + Vector3.up * verticalSpeed) * Time.deltaTime);
            if (move.sqrMagnitude > 0.01f) transform.forward = move;

            if (game != null && transform.position.y < game.killHeight) game.LoseLife("You fell!");
        }

        public void SetColour(int index)
        {
            colourIndex = index;
            ApplyColour();
        }

        void ApplyColour()
        {
            if (body == null || OrvynGameManager.Instance == null) return;
            Color colour = OrvynGameManager.Instance.ColourOf(colourIndex);
            Material material = body.material;   // this player's own copy of the material
            if (material.HasProperty("_BaseColor")) material.SetColor("_BaseColor", colour);
            if (material.HasProperty("_Color")) material.SetColor("_Color", colour);
        }

        public void Respawn(float freezeSeconds = 0f)
        {
            controller.enabled = false;   // a CharacterController must be off to be moved directly
            transform.position = spawn;
            controller.enabled = true;
            verticalSpeed = 0;
            frozenUntil = Time.time + freezeSeconds;
        }

        public void ResetForNewGame()
        {
            Respawn();
            SetColour(startColour);
        }
    }
}
