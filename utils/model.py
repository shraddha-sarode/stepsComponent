import cv2
import numpy as np
import os
from collections import deque

# ---------------- LOAD MODEL ----------------
import os

try:
    from cvzone.HandTrackingModule import HandDetector
    from cvzone.ClassificationModule import Classifier

    # 🔥 Get absolute base path
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    MODEL_PATH = os.path.join(BASE_DIR, "Models", "EmergencyModel", "keras_model.h5")
    LABEL_PATH = os.path.join(BASE_DIR, "Models", "EmergencyModel", "labels.txt")

    # 🔍 Debug check
    print("MODEL PATH:", MODEL_PATH)
    print("MODEL EXISTS:", os.path.exists(MODEL_PATH))

    classifier = Classifier(MODEL_PATH, LABEL_PATH)

    MODEL_LOADED = True
    print("✅ Model Loaded Successfully")

except Exception as e:
    MODEL_LOADED = False
    print(f"❌ Model not loaded: {e}")


labels = ["Breathless", "Cold", "Cough", "Help", "Vomit"]

sentences = {
    "Cough":      "I am not feeling well because I have a cough.",
    "Cold":       "I am feeling cold.",
    "Breathless": "I am feeling breathless.",
    "Help":       "I need help.",
    "Vomit":      "I feel like vomiting."
}

# ---------------- HAND DETECTOR ----------------
try:
    detector = HandDetector(maxHands=2)
except Exception as e:
    print(f"[WARNING] HandDetector not initialized: {e}")
    detector = None

cap = cv2.VideoCapture(0)

offset = 20
imgSize = 300

# ---------------- STABILITY BUFFER ----------------
history = deque(maxlen=5)

def get_stable_prediction(pred):
    history.append(pred)
    if history.count(pred) == 5:
        return pred
    return "Detecting..."

# ---------------- GLOBAL STATE ----------------
latest_label    = "Waiting for hand..."
latest_sentence = ""
latest_accuracy = "0.00%"


def generate_frames():
    global latest_label, latest_sentence, latest_accuracy

    while True:
        success, img = cap.read()
        if not success:
            continue

        imgOutput = img.copy()

        label    = "Waiting for hand..."
        sentence = ""
        accuracy = "0.00%"

        if detector is not None:
            hands, img = detector.findHands(img)

            # ✅ 1. NO HAND DETECTED
            if not hands:
                latest_label    = "No Hand Detected"
                latest_sentence = ""
                latest_accuracy = "0.00%"

            else:
                height, width, _ = img.shape

                # Bounding box logic
                if len(hands) == 2:
                    x1, y1, w1, h1 = hands[0]['bbox']
                    x2, y2, w2, h2 = hands[1]['bbox']
                    x_min = max(0, min(x1, x2) - offset)
                    y_min = max(0, min(y1, y2) - offset)
                    x_max = min(width,  max(x1+w1, x2+w2) + offset)
                    y_max = min(height, max(y1+h1, y2+h2) + offset)
                else:
                    x, y, w, h = hands[0]['bbox']
                    x_min = max(0, x - offset)
                    y_min = max(0, y - offset)
                    x_max = min(width,  x + w + offset)
                    y_max = min(height, y + h + offset)

                if x_max > x_min and y_max > y_min:
                    imgCrop  = img[y_min:y_max, x_min:x_max]
                    imgWhite = np.ones((imgSize, imgSize, 3), np.uint8) * 255

                    cropH, cropW = imgCrop.shape[:2]
                    aspectRatio  = cropH / cropW

                    if aspectRatio > 1:
                        scale  = imgSize / cropH
                        newW   = int(cropW * scale)
                        resized = cv2.resize(imgCrop, (newW, imgSize))
                        wGap   = (imgSize - newW) // 2
                        imgWhite[:, wGap:wGap+newW] = resized
                    else:
                        scale  = imgSize / cropW
                        newH   = int(cropH * scale)
                        resized = cv2.resize(imgCrop, (imgSize, newH))
                        hGap   = (imgSize - newH) // 2
                        imgWhite[hGap:hGap+newH, :] = resized

                    # ---------------- PREDICTION ----------------
                    if MODEL_LOADED:
                        prediction, index = classifier.getPrediction(imgWhite, draw=False)

                        confidence = float(prediction[index])
                        predicted_label = labels[index]

                        # ✅ 2. CONFIDENCE FILTER
                        if confidence < 0.80:
                            label = "Unclear Sign"
                            sentence = ""
                        else:
                            # ✅ 3. STABILITY FILTER
                            stable_label = get_stable_prediction(predicted_label)

                            if stable_label == "Detecting...":
                                label = "Detecting..."
                                sentence = ""
                            else:
                                label = stable_label
                                sentence = sentences.get(label, "")

                        accuracy = f"{confidence * 100:.2f}%"

                    else:
                        label = "Model Not Loaded"
                        accuracy = "0.00%"

                    # Update global values
                    latest_label    = label
                    latest_sentence = sentence
                    latest_accuracy = accuracy

                    # Draw box
                    cv2.rectangle(imgOutput,
                                  (x_min, y_min), (x_max, y_max),
                                  (255, 0, 255), 3)

                    cv2.putText(imgOutput, f"{label} ({accuracy})",
                                (x_min, y_min - 10),
                                cv2.FONT_HERSHEY_COMPLEX, 0.8,
                                (0, 255, 0), 2)

        # Encode frame
        ret, buffer = cv2.imencode('.jpg', imgOutput)
        frame = buffer.tobytes()

        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + frame + b'\r\n')