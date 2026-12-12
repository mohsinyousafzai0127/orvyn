// Orvyn Game Kit: the rules, score, lives, timer and on-screen text of a game built by Orvyn.
// Orvyn's build_game command puts this on the "OrvynGame" object and fills in the fields below.
// Modes:
//   gates   - reach the goal; coloured gates only let you through in their colour (Chameleon Gate)
//   match   - a target colour is shown; when the timer ends, every tile of another colour vanishes,
//             so stand on the right colour (Match the Colour)
//   collect - collect the coins before time runs out and avoid hazards
using UnityEngine;

namespace Orvyn.GameKit
{
    public class OrvynGameManager : MonoBehaviour
    {
        public string title = "Orvyn Game";
        public string goal = "Reach the goal.";
        public string mode = "gates";
        public Color[] palette = { Color.red, Color.green, Color.blue };
        public string[] paletteNames = { "red", "green", "blue" };
        public bool numberKeysChangeColour = true;
        public int lives = 3;
        public float timeLimit = 0;          // seconds, 0 = no limit
        public int coinsToWin = 0;           // collect mode (0 = all coins)
        public float roundTime = 5;          // match mode
        public int roundsToWin = 5;          // match mode
        public float killHeight = -10;       // falling below this costs a life

        public static OrvynGameManager Instance { get; private set; }
        public int Score { get; private set; }
        public int TargetColour { get; private set; }
        public bool Finished => state != State.Playing;

        enum State { Playing, Won, Lost }
        State state = State.Playing;
        float timeLeft;
        float roundLeft;
        int coinsTotal;
        int startLives;
        bool hasGoal;
        string flash = "";
        float flashUntil;
        float safeUntil;
        GUIStyle big, normal;

        void Awake() => Instance = this;

        /// <summary>All objects with this piece, including hidden ones (Unity 6 renamed the old function).</summary>
        public static T[] FindAll<T>() where T : Object
        {
#if UNITY_2022_2_OR_NEWER
            return FindObjectsByType<T>(FindObjectsInactive.Include, FindObjectsSortMode.None);
#else
            return FindObjectsOfType<T>(true);
#endif
        }

        void Start()
        {
            startLives = lives;
            coinsTotal = FindAll<OrvynCoin>().Length;
            hasGoal = FindAll<OrvynGoal>().Length > 0;
            if (coinsToWin <= 0) coinsToWin = coinsTotal;
            Restart();
        }

        /// <summary>Start again without reloading the scene (the scene may be unsaved or not in Build Settings).</summary>
        void Restart()
        {
            state = State.Playing;
            lives = startLives;
            Score = 0;
            timeLeft = timeLimit;
            flash = "";
            safeUntil = 0;
            foreach (OrvynCoin coin in FindAll<OrvynCoin>()) coin.gameObject.SetActive(true);
            foreach (OrvynColorTile tile in FindAll<OrvynColorTile>()) tile.Show(true);
            if (OrvynPlayer.Instance != null) OrvynPlayer.Instance.ResetForNewGame();
            if (mode == "match") NewRound();
        }

        void Update()
        {
            if (OrvynInput.RestartPressed())
            {
                Restart();
                return;
            }
            if (state != State.Playing) return;
            if (timeLimit > 0)
            {
                timeLeft -= Time.deltaTime;
                if (timeLeft <= 0)
                {
                    timeLeft = 0;
                    if (mode == "match") Win(); else Lose("Time is up!");
                }
            }
            if (mode == "match") UpdateRound();
        }

        // ---------- match mode ----------
        void NewRound()
        {
            int previous = TargetColour;
            TargetColour = Random.Range(0, palette.Length);
            if (palette.Length > 1 && TargetColour == previous) TargetColour = (TargetColour + 1) % palette.Length;
            roundLeft = roundTime;
            foreach (OrvynColorTile tile in FindAll<OrvynColorTile>()) tile.Show(true);
        }

        void UpdateRound()
        {
            roundLeft -= Time.deltaTime;
            if (roundLeft > 0) return;
            foreach (OrvynColorTile tile in FindAll<OrvynColorTile>())
                tile.Show(tile.colourIndex == TargetColour);   // wrong colours vanish
            if (roundLeft < -1.5f)   // 1.5 s later: count the round and start a new one
            {
                Score++;
                Flash("Round survived!");
                if (Score >= roundsToWin) Win(); else NewRound();
            }
        }

        // ---------- called by the pieces ----------
        public void AddCoin()
        {
            Score++;
            if (mode == "collect" && Score >= coinsToWin)
            {
                if (hasGoal) Flash("All coins! Now reach the goal.");
                else Win();
            }
        }

        public void LoseLife(string reason)
        {
            if (state != State.Playing || Time.time < safeUntil) return;
            safeUntil = Time.time + 2f;   // a short safe time after losing a life, so one fall costs one life
            lives--;
            Flash(reason);
            if (lives <= 0) Lose(reason);
            // in match mode the tiles may still be hidden: hold the player still until they are back
            else if (OrvynPlayer.Instance != null) OrvynPlayer.Instance.Respawn(mode == "match" ? 1.6f : 0f);
        }

        public void ReachedGoal()
        {
            if (state != State.Playing) return;
            if (mode == "collect" && Score < coinsToWin)
            {
                Flash($"Collect {coinsToWin - Score} more coins first!");
                return;
            }
            Win();
        }

        public void Flash(string text)
        {
            flash = text;
            flashUntil = Time.time + 2f;
        }

        void Win() => state = State.Won;

        void Lose(string reason)
        {
            state = State.Lost;
            flash = reason;
            flashUntil = float.MaxValue;
        }

        public Color ColourOf(int index) => palette.Length == 0 ? Color.white : palette[Mathf.Clamp(index, 0, palette.Length - 1)];
        public string NameOf(int index) => paletteNames.Length == 0 ? "" : paletteNames[Mathf.Clamp(index, 0, paletteNames.Length - 1)];

        // ---------- on-screen text (IMGUI: needs no Canvas or extra packages) ----------
        void OnGUI()
        {
            if (big == null)
            {
                big = new GUIStyle(GUI.skin.label) { fontSize = 44, fontStyle = FontStyle.Bold, alignment = TextAnchor.MiddleCenter };
                normal = new GUIStyle(GUI.skin.label) { fontSize = 18 };
            }
            string colours = "";
            if (numberKeysChangeColour)
                for (int i = 0; i < paletteNames.Length && i < 9; i++) colours += $"  {i + 1}={paletteNames[i]}";
            string status = $"<b>{title}</b>\n{goal}\nScore: {Score}   Lives: {lives}";
            if (timeLimit > 0) status += $"   Time: {Mathf.CeilToInt(timeLeft)}";
            status += $"\nWASD/arrows move, Space jump{(colours == "" ? "" : ",")}{colours}   R restart";
            normal.richText = true;
            GUI.Label(new Rect(16, 12, 900, 120), status, normal);

            if (OrvynPlayer.Instance != null)
                Swatch(new Rect(16, 130, 140, 28), ColourOf(OrvynPlayer.Instance.colourIndex), "You: " + NameOf(OrvynPlayer.Instance.colourIndex));
            if (mode == "match" && state == State.Playing)
            {
                string text = roundLeft > 0 ? $"Stand on {NameOf(TargetColour).ToUpper()}  {Mathf.CeilToInt(roundLeft)}" : NameOf(TargetColour).ToUpper() + "!";
                Swatch(new Rect(Screen.width / 2 - 200, 20, 400, 50), ColourOf(TargetColour), text);
            }
            if (state == State.Won)
                GUI.Label(new Rect(0, Screen.height / 2 - 60, Screen.width, 120), "YOU WIN!\n<size=22>Press R to play again</size>", Rich(big));
            else if (state == State.Lost)
                GUI.Label(new Rect(0, Screen.height / 2 - 60, Screen.width, 120), $"GAME OVER\n<size=22>{flash}  Press R to try again</size>", Rich(big));
            else if (Time.time < flashUntil && flash != "")
                GUI.Label(new Rect(0, Screen.height / 2 - 140, Screen.width, 60), flash, big);
        }

        static GUIStyle Rich(GUIStyle style)
        {
            style.richText = true;
            return style;
        }

        void Swatch(Rect rect, Color colour, string text)
        {
            Color old = GUI.color;
            GUI.color = colour;
            GUI.DrawTexture(rect, Texture2D.whiteTexture);
            GUI.color = (colour.r * 0.3f + colour.g * 0.59f + colour.b * 0.11f) > 0.5f ? Color.black : Color.white;
            var style = new GUIStyle(normal) { alignment = TextAnchor.MiddleCenter, fontStyle = FontStyle.Bold };
            GUI.Label(rect, text, style);
            GUI.color = old;
        }
    }
}
