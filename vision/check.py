from worker import cv2, dictionary, identify, report
import numpy as np

frame = np.full((300, 500), 255, np.uint8)
frame[50:150, 50:150] = cv2.aruco.generateImageMarker(dictionary, 0, 100)
tags = {"0": "H01", "1": "H02"}
assert "H01" in identify(frame, tags, [(0, 0, 200, 200)])
assert not identify(frame, tags, [(0, 0, 200, 200), (0, 0, 160, 160)])
frame[50:150, 200:300] = cv2.aruco.generateImageMarker(dictionary, 1, 100)
assert not identify(frame, tags, [(0, 0, 400, 200)])
assert len(identify(frame, tags)) == 2
assert report({"H01": [True] * 15 + [False] * 15})[0]["value"] == 50
assert report({"H02": [False]}) == [{"kind": "uncertain"}]
print("Marker, ambiguity and movement checks passed")
