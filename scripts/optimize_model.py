import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from ultralytics import YOLO

print("Downloading and optimizing YOLOv8n-pose...")
model = YOLO('yolov8n-pose.pt')

model.export(format='onnx', imgsz=640, opset=12, simplify=True)
print("Model exported to yolov8n-pose.onnx")
print("Run this ONCE before the hackathon demo.")
