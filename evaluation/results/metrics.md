# Plant-health evaluation

Test set: **80 images** (40 healthy, 40 unhealthy). Positive class = unhealthy.

| Method | Accuracy | Precision | Recall | F1 | Avg time / image | FPS |
|---|---|---|---|---|---|---|
| OpenCV leaf colour (HSV) | 70.0% | 70.0% | 70.0% | 70.0% | 2.9 ms | 343.8 |
| Gemini vision API | 92.5% | 88.6% | 97.5% | 92.9% | 6708.2 ms | 0.1 |

OpenCV threshold: green share >= 0.955, chosen on a separate calibration set (tools/calibrate_cv.py). For reference, the best threshold on this test set would be 0.950 -> 75.0%.
