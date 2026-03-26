# Online Proctoring System > 2025-09-01 5:40pm
https://universe.roboflow.com/ajay-w9wa3/online-proctoring-system-x27ou-ywb86

Provided by a Roboflow user
License: CC BY 4.0

**📝 Description:**
This dataset is created to support the development of AI-based online proctoring systems, focusing on detecting faces and surrounding objects that may influence the integrity of remote exams. It includes a rich variety of images captured in realistic conditions, simulating online exam environments.

The dataset provides high-quality annotations for commonly encountered objects in a test-taking setting and helps enable models that detect presence, behavior, and potential anomalies during remote assessments.

**📊 Dataset Summary:**
- Total Images: 15,489
- Image Size: Resized to 640×640 (stretched)
- Preprocessing: Auto-orient applied
- Augmentations:
        1. Flip: Horizontal
        2. Rotation: ±15°
        3. Saturation: ±25%
        4. Brightness: ±15%
        5. Noise: Up to 0.1% of pixels
        6. Each training image generates 2 augmented samples

**🧠 Annotation Classes:**
| Class Name | Count | Description|
| --- | --- |--- |
| person       | 	13,334 | Individual being monitored |
| cell phone  | 3,437 | Mobile phones potentially used for cheating |
| book| 1,935 | Books or notebooks seen on desks |
| tv| 1,103 | Televisions visible in the background |
| laptop | 702 | Laptops used for taking the exam or distraction |
| headphone | 673 | Headphones or earphones used during exams |

**💡 Use Cases:**
- Student presence & posture detection
- Unauthorized object monitoring
- Head and gaze tracking
- Cheating prevention in remote education
- Behavioral analytics during online tests

**🔖 Licensing & Citation:**
&gt;&gt;Please credit this dataset if used in your research or commercial projects. Licensing terms should be clearly defined in your Kaggle settings (e.g., CC BY 4.0 or custom terms).