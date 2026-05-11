from flask import Flask, render_template, Response, jsonify, request
import logging
import os
import time
import threading

app = Flask(__name__)
app.config['TEMPLATES_AUTO_RELOAD'] = False
logging.basicConfig(level=logging.INFO)

# ✅ Load detection model once
import utils.model as m

# 📁 Video folder for Text→Sign — absolute so it works from any launch directory
BASE_DIR     = os.path.dirname(os.path.abspath(__file__))
VIDEO_FOLDER = os.path.join(BASE_DIR, "static", "videos")

# ─────────────────────────────────────────────
#  Shared in-memory message store (AJAX polling)
# ─────────────────────────────────────────────
_store_lock = threading.Lock()

# Two message channels:
#   patient → doctor : sign detections (text)
#   doctor  → patient: typed text (sign videos)
message_store = {
    "patient_to_doctor": {          # updated by /api/patient/push
        "sentence": "",
        "label": "",
        "accuracy": "0%",
        "timestamp": 0
    },
    "doctor_to_patient": {          # updated by /api/doctor/push
        "sentence": "",
        "videos": [],
        "timestamp": 0
    }
}

# ─────────────────────────────────────────────
#  PAGES
# ─────────────────────────────────────────────
@app.route("/")
def home():
    return render_template("home.html")

@app.route("/patient")
def patient():
    return render_template("patient.html")

@app.route("/doctor")
def doctor():
    return render_template("doctor.html")


# ─────────────────────────────────────────────
#  VIDEO STREAM  (patient camera)
# ─────────────────────────────────────────────
@app.route("/video")
def video():
    try:
        return Response(
            m.generate_frames(),
            mimetype='multipart/x-mixed-replace; boundary=frame'
        )
    except Exception as e:
        logging.error(f"Video error: {e}")
        return jsonify({"error": str(e)}), 500


# ─────────────────────────────────────────────
#  PATIENT APIs
# ─────────────────────────────────────────────
@app.route("/api/patient/push", methods=["POST"])
def patient_push():
    """
    Called by patient.html to publish the latest sign detection
    so the doctor screen can poll and display it.
    """
    data = request.get_json(silent=True) or {}
    with _store_lock:
        message_store["patient_to_doctor"].update({
            "sentence": data.get("sentence", ""),
            "label":    data.get("label", ""),
            "accuracy": data.get("accuracy", "0%"),
            "timestamp": time.time()
        })
    return jsonify({"ok": True})


@app.route("/api/patient/poll")
def patient_poll():
    """
    Called by patient.html to receive messages typed by the doctor.
    Returns videos list for Text→Sign playback.
    """
    with _store_lock:
        payload = dict(message_store["doctor_to_patient"])
    return jsonify(payload)


@app.route("/get_prediction")
def get_prediction():
    """Original endpoint kept for compatibility."""
    try:
        return jsonify({
            "label":    m.latest_label,
            "sentence": m.latest_sentence,
            "accuracy": m.latest_accuracy
        })
    except Exception as e:
        logging.error(f"Prediction error: {e}")
        return jsonify({"error": str(e)}), 500


# ─────────────────────────────────────────────
#  DOCTOR APIs
# ─────────────────────────────────────────────
@app.route("/api/doctor/push", methods=["POST"])
def doctor_push():
    """
    Called by doctor.html when the doctor submits typed text.
    Converts text→video list and stores for patient to poll.
    """
    data = request.get_json(silent=True) or {}
    sentence = data.get("sentence", "").strip().upper()

    videos = []
    if sentence:
        for word in sentence.split():
            word_path = os.path.join(VIDEO_FOLDER, f"{word}.mp4")
            if os.path.exists(word_path):
                videos.append(f"{word}.mp4")
            else:
                for letter in word:
                    letter_path = os.path.join(VIDEO_FOLDER, f"{letter}.mp4")
                    if os.path.exists(letter_path):
                        videos.append(f"{letter}.mp4")

    ts = time.time()
    with _store_lock:
        message_store["doctor_to_patient"].update({
            "sentence": sentence,
            "videos":   videos,
            "timestamp": ts
        })
    logging.info(f"Doctor push: sentence='{sentence}', videos={videos}, ts={ts}")
    return jsonify({"ok": True, "videos": videos, "timestamp": ts})


@app.route("/api/doctor/poll")
def doctor_poll():
    """
    Called by doctor.html to receive sign-language detections
    from the patient screen.
    """
    with _store_lock:
        payload = dict(message_store["patient_to_doctor"])
    return jsonify(payload)


# ─────────────────────────────────────────────
#  LEGACY ROUTES (kept for backward compat)
# ─────────────────────────────────────────────
@app.route("/test")
def test():
    return render_template("test.html")


@app.route("/reverse", methods=["GET", "POST"])
def reverse():
    videos = []
    sentence = ""
    if request.method == "POST":
        sentence = request.form.get("sentence", "").strip().upper()
        if sentence:
            for word in sentence.split():
                word_path = os.path.join(VIDEO_FOLDER, f"{word}.mp4")
                if os.path.exists(word_path):
                    videos.append(f"{word}.mp4")
                else:
                    for letter in word:
                        lp = os.path.join(VIDEO_FOLDER, f"{letter}.mp4")
                        if os.path.exists(lp):
                            videos.append(f"{letter}.mp4")
    return render_template("reverse.html", sentence=sentence, videos=videos)


# ─────────────────────────────────────────────
#  ERROR HANDLERS
# ─────────────────────────────────────────────
@app.route("/api/debug/videos")
def debug_videos():
    """Quick diagnostic — visit this URL to verify video folder is found correctly."""
    exists  = os.path.isdir(VIDEO_FOLDER)
    count   = len([f for f in os.listdir(VIDEO_FOLDER) if f.endswith(".mp4")]) if exists else 0
    sample  = sorted([f for f in os.listdir(VIDEO_FOLDER) if f.endswith(".mp4")])[:10] if exists else []
    return jsonify({
        "video_folder": VIDEO_FOLDER,
        "folder_exists": exists,
        "total_mp4_files": count,
        "sample_files": sample
    })



def not_found(error):
    return jsonify({"error": "Route not found"}), 404

@app.errorhandler(500)
def server_error(error):
    return jsonify({"error": "Server error"}), 500


if __name__ == "__main__":
    app.run(debug=True, use_reloader=False, host='0.0.0.0', port=5000)