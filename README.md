# Exam Guard AI: Advanced In-Browser Proctoring System

**Exam Guard AI** is a state-of-the-art, AI-powered online examination proctoring system. It leverages cutting-edge computer vision and machine learning (YOLOv8, MediaPipe) to ensure exam integrity by monitoring student behavior in real-time directly through the web browser.

---

## 🌟 Key Features

### 🛡️ Intelligent Proctoring
- **AI Behavior Analysis**: Detects anomalies like looking away, multiple people in the frame, or presence of unauthorized objects.
- **Electronic Device Detection**: Real-time identification of mobile phones, tablets, and other electronic distractions using contour analysis and YOLOv8 models.
- **Adaptive Proctoring Engine**: Dynamically adjusts monitoring sensitivity based on the candidate's behavioral baseline.
- **Live Monitoring Dashboard**: Teachers can monitor ongoing exams with real-time alerts for any detected malpractice.

### 👤 User Roles
- **Admin**: Manage institutions, teachers, and review comprehensive malpractice reports.
- **Teacher**: Create question papers, schedule exams, and monitor students live.
- **Student**: Register, calibrate behavioral baseline, and take exams in a secure environment.

### 📊 Comprehensive Management
- **Automated Grading**: Instant calculation of objective results upon submission.
- **Detailed Malpractice Reports**: Logs every violation with timestamps and evidence for post-exam review.
- **Behavioral Baseline Calibration**: Learns a student's normal behavior (eye movement, posture) before the exam starts to reduce false positives.

---

## 🚀 Technology Stack

- **Backend**: Django (Python)
- **Frontend**: HTML5, Vanilla CSS, JavaScript
- **AI/ML**:
  - **OpenCV**: Core image processing and real-time computer vision logic.
  - **YOLOv11 / YOLOv8**: High-speed object detection for unauthorized items (phones, books).
  - **MediaPipe**: Used for high-precision face mesh, landmark detection, and gaze tracking.
  - **OpenCV Haar Cascades**: Used for face presence checks and basic photo verification in the current implementation.
  - **PyAudio**: Real-time audio thresholding and speech detection.
- **Database**: SQLite (Development) / PostgreSQL (Production ready)

---

## 🤖 AI Models & Algorithms

### 1. Object Detection (YOLOv11)
The system utilizes the **YOLOv11 (You Only Look Once)** architecture for real-time object detection. 
- **Model**: `yolo11s.pt` (Small version for better performance on edge devices).
- **Target Objects**: Cell phones, books, and laptops.
- **Algorithm**: Non-Maximum Suppression (NMS) to eliminate duplicate bounding boxes and ensure high-precision detection.

### 2. Facial Analysis (MediaPipe Face Mesh)
For precise behavioral monitoring, we use **MediaPipe’s Face Mesh** which provides 468 3D facial landmarks.
- **Technique**: Landmark-based gaze tracking.
- **Algorithm**: We calculate the **Horizontal Gaze Ratio** by averaging the coordinates of the iris and eye corners to determine if the student is looking left, right, or away from the screen.

### 3. Behavioral Anomaly Detection
Instead of a one-size-fits-all approach, we use a **Personalized Baseline Algorithm**.
- **The Technique**: Calibration phase learns the student's unique "Normal Profile" (e.g., average blink rate, head movement frequency).
- **The Algorithm**: **Z-Score / Deviation Analysis**. The system flags an anomaly if current metrics deviate from the baseline by more than a predefined threshold (e.g., > 1.5x standard deviation).

### 4. Electronic Device Detection (Heuristic-Based)
As a secondary fallback to YOLO, the system employs **Geometric Contour Analysis**.
- **Algorithm**:
  1. **Canny Edge Detection** to find contours.
  2. **ApproxPolyDP** to approximate shapes.
  3. **Aspect Ratio Filtering**: Identifying rectangular shapes (phones/tablets) based on width-to-height ratios.
  4. **Brightness Analysis**: Checking for self-illuminated regions (screens) using ROI mean brightness.

### 5. Audio Monitoring (Threshold Detection)
- **Algorithm**: **RMS (Root Mean Square) Thresholding**.
- **Process**: Captures raw audio chunks using PyAudio, calculates the energy level, and triggers a "Speech Detected" event if the signal exceeds the environmental noise floor.

---

## 📋 Prerequisites

- Python 3.10
- Webcam (for proctoring features)
- Requirements listed in `requirements.txt`

Do not reuse the checked-in `venv`/`.venv` folders after copying this project to a new machine. Those launchers point to the original developer's local Python path and will not work reliably on another system.
Verify the interpreter first with `py -3.10 --version`.

---

## 🛠️ Installation & Setup

1. **Clone the repository**:
   ```bash
   git clone https://github.com/HelpRam/An-Inbrowser-Proctoring-System.git
   cd Exam-Proctoring-System
   ```

2. **Set up a fresh virtual environment**:
   ```powershell
   py -3.10 -m venv .venv
   .\.venv\Scripts\activate
   ```

3. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```
   This default install path does not require compiling `dlib`.

   Optional:
   If you later add `face_recognition`-based identity matching on Windows with Python 3.10, install the bundled wheel and optional packages with:
   ```powershell
   pip install -r requirements_optional_face_recognition.txt
   ```

4. **Move into the Django project folder**:
   ```powershell
   cd .\Exam-guard-AI
   ```

5. **Initialize Database**:
   ```powershell
   python manage.py makemigrations
   python manage.py migrate
   ```

6. **Create an Admin/Superuser**:
   ```powershell
   python manage.py createsuperuser
   # OR use the automated scripts
   python create_admin.py
   ```

7. **Run the Server**:
   ```powershell
   python manage.py runserver
   ```

---

## 📂 Project Structure

- `Exam-guard-AI/manage.py`: Django entry point.
- `Exam-guard-AI/proctoring/`: Core Django app containing the logic.
- `Exam-guard-AI/proctoring/ml_models/`: AI model helpers and detection code.
- `Exam-guard-AI/static/`: CSS, JS, and image assets.
- `Exam-guard-AI/templates/`: HTML structures for different user roles.

---

## 📜 License

This project is licensed under the MIT License - see the LICENSE file for details.

---

## 🤝 Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

**Developed by the Exam Guard AI Team**
