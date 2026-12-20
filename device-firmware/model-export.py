from ultralytics import YOLO
model = YOLO("yolov8n.pt") # downloads ~6 MB weights once
model.export(format="ncnn", imgsz=320)
# Creates folder: yolov8n_ncnn_model/ (contains model.ncnn.param & model.ncnn.bin)
