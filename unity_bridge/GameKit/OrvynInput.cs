// Orvyn Game Kit: keyboard input that works with BOTH of Unity's input systems.
// Project Settings > Player > Active Input Handling can be "Input Manager (Old)", "Input System
// Package (New)" or "Both". Unity defines ENABLE_INPUT_SYSTEM when the new one is on, so the
// right code is chosen when the project compiles.
using UnityEngine;
#if ENABLE_INPUT_SYSTEM
using UnityEngine.InputSystem;
#endif

namespace Orvyn.GameKit
{
    public static class OrvynInput
    {
        /// <summary>Left/right (-1..1) and forward/back (-1..1) from WASD or the arrow keys.</summary>
        public static Vector2 Move()
        {
            float x = 0, y = 0;
            if (Held(KeyName.Right) || Held(KeyName.D)) x += 1;
            if (Held(KeyName.Left) || Held(KeyName.A)) x -= 1;
            if (Held(KeyName.Up) || Held(KeyName.W)) y += 1;
            if (Held(KeyName.Down) || Held(KeyName.S)) y -= 1;
            return new Vector2(x, y);
        }

        public static bool JumpPressed() => Pressed(KeyName.Space);
        public static bool RestartPressed() => Pressed(KeyName.R);

        /// <summary>Which number key (1 to 9) was pressed this frame, or 0 for none.</summary>
        public static int NumberPressed()
        {
            for (int n = 1; n <= 9; n++)
                if (Pressed(KeyName.Digit1 + (n - 1))) return n;
            return 0;
        }

        public enum KeyName { W, A, S, D, Up, Down, Left, Right, Space, R, Digit1, Digit2, Digit3, Digit4, Digit5, Digit6, Digit7, Digit8, Digit9 }

#if ENABLE_INPUT_SYSTEM
        static Key ToKey(KeyName k)
        {
            switch (k)
            {
                case KeyName.W: return Key.W;
                case KeyName.A: return Key.A;
                case KeyName.S: return Key.S;
                case KeyName.D: return Key.D;
                case KeyName.Up: return Key.UpArrow;
                case KeyName.Down: return Key.DownArrow;
                case KeyName.Left: return Key.LeftArrow;
                case KeyName.Right: return Key.RightArrow;
                case KeyName.Space: return Key.Space;
                case KeyName.R: return Key.R;
                default: return Key.Digit1 + (k - KeyName.Digit1);
            }
        }

        static bool Held(KeyName k) => Keyboard.current != null && Keyboard.current[ToKey(k)].isPressed;
        static bool Pressed(KeyName k) => Keyboard.current != null && Keyboard.current[ToKey(k)].wasPressedThisFrame;
#else
        static KeyCode ToKey(KeyName k)
        {
            switch (k)
            {
                case KeyName.W: return KeyCode.W;
                case KeyName.A: return KeyCode.A;
                case KeyName.S: return KeyCode.S;
                case KeyName.D: return KeyCode.D;
                case KeyName.Up: return KeyCode.UpArrow;
                case KeyName.Down: return KeyCode.DownArrow;
                case KeyName.Left: return KeyCode.LeftArrow;
                case KeyName.Right: return KeyCode.RightArrow;
                case KeyName.Space: return KeyCode.Space;
                case KeyName.R: return KeyCode.R;
                default: return KeyCode.Alpha1 + (k - KeyName.Digit1);
            }
        }

        static bool Held(KeyName k) => Input.GetKey(ToKey(k));
        static bool Pressed(KeyName k) => Input.GetKeyDown(ToKey(k));
#endif
    }
}
