// Orvyn Game Kit: touching a hazard costs a life. It can slide left and right.
using UnityEngine;

namespace Orvyn.GameKit
{
    public class OrvynHazard : MonoBehaviour
    {
        public float moveDistance = 0f;   // metres to each side, 0 = stands still
        public float moveSpeed = 2f;
        Vector3 start;

        void Start() => start = transform.position;

        void Update()
        {
            if (moveDistance <= 0) return;
            float offset = Mathf.PingPong(Time.time * moveSpeed, moveDistance * 2) - moveDistance;
            transform.position = start + new Vector3(offset, 0, 0);
        }

        void OnTriggerEnter(Collider other)
        {
            if (other.GetComponent<OrvynPlayer>() == null) return;
            if (OrvynGameManager.Instance != null) OrvynGameManager.Instance.LoseLife("Ouch! You hit a hazard.");
        }
    }
}
