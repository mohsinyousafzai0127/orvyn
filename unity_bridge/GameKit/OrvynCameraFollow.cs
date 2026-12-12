// Orvyn Game Kit: the camera follows the player from behind and above.
using UnityEngine;

namespace Orvyn.GameKit
{
    public class OrvynCameraFollow : MonoBehaviour
    {
        public Transform target;
        public Vector3 offset = new Vector3(0, 7, -9);
        public float smooth = 5f;

        void LateUpdate()
        {
            if (target == null) return;
            transform.position = Vector3.Lerp(transform.position, target.position + offset, smooth * Time.deltaTime);
            transform.LookAt(target.position + Vector3.up);
        }
    }
}
