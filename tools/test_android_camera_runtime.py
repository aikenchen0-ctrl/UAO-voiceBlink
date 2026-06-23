from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MANIFEST_FILE = ROOT / "app" / "src" / "main" / "AndroidManifest.xml"
JAVA_FILE = ROOT / "app" / "src" / "main" / "java" / "com" / "twinkle" / "android" / "MainActivity.java"
GRADLE_FILE = ROOT / "app" / "build.gradle.kts"
GRADLE_PROPERTIES_FILE = ROOT / "gradle.properties"


def test_manifest_declares_camera_permission_for_visual_runtime():
    manifest = MANIFEST_FILE.read_text(encoding="utf-8")

    assert '<uses-permission android:name="android.permission.CAMERA" />' in manifest


def test_activity_requests_camera_permission_for_blink_visual_labeling_by_default():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "import java.util.ArrayList;" in source
    assert "private static final int REQUEST_RUNTIME_PERMISSIONS" in source
    assert "private boolean cameraRequestedByIntent = true;" in source
    assert 'androidCameraRuntimeEnabled = booleanExtra("android_camera_runtime_enabled", false, "android_camera_runtime_enabled", "android-camera-runtime-enabled")' in source
    assert 'listCameras = booleanExtra("list_cameras", false, "list_cameras", "list-cameras")' in source
    assert "boolean noCamera = booleanExtra(\"no_camera\", false, \"no_camera\", \"no-camera\")" in source
    assert 'boolean blinkModeRequested = "blink".equals(choiceExtra("mode", "blink", new String[]{"wave", "blink"}));' in source
    assert "cameraRequestedByIntent = (androidCameraRuntimeEnabled || listCameras || blinkModeRequested) && !noCamera" in source
    assert "ensureRuntimePermissions()" in source
    assert "permissions.add(Manifest.permission.RECORD_AUDIO)" in source
    assert "cameraRequestedByIntent" in source
    assert "permissions.add(Manifest.permission.CAMERA)" in source
    assert "requestPermissions(permissions.toArray(new String[0]), REQUEST_RUNTIME_PERMISSIONS)" in source
    assert "initializePython()" in source[source.index("private void ensureRuntimePermissions") :]


def test_gradle_declares_camerax_video_runtime_dependencies():
    gradle = GRADLE_FILE.read_text(encoding="utf-8")

    assert "val cameraxVersion" in gradle
    assert 'implementation("androidx.camera:camera-core:$cameraxVersion")' in gradle
    assert 'implementation("androidx.camera:camera-camera2:$cameraxVersion")' in gradle
    assert 'implementation("androidx.camera:camera-lifecycle:$cameraxVersion")' in gradle
    assert 'implementation("androidx.camera:camera-video:$cameraxVersion")' in gradle
    assert 'implementation("androidx.camera:camera-view:$cameraxVersion")' in gradle


def test_gradle_declares_mediapipe_face_landmarker_runtime_dependency():
    gradle = GRADLE_FILE.read_text(encoding="utf-8")

    assert 'implementation("com.google.mediapipe:tasks-vision:0.10.14")' in gradle


def test_gradle_enables_androidx_for_camerax_dependencies():
    properties = GRADLE_PROPERTIES_FILE.read_text(encoding="utf-8")

    assert "android.useAndroidX=true" in properties


def test_activity_records_camera_mp4_into_active_session_when_enabled():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "import androidx.camera.video.FileOutputOptions;" in source
    assert "import androidx.camera.video.Recorder;" in source
    assert "import androidx.camera.video.Recording;" in source
    assert "import androidx.camera.video.VideoCapture;" in source
    assert "private Recording activeCameraRecording;" in source
    assert "private boolean androidCameraRuntimeEnabled = false;" in source
    assert "androidCameraRuntimeEnabled = booleanExtra(\"android_camera_runtime_enabled\", false, \"android_camera_runtime_enabled\", \"android-camera-runtime-enabled\")" in source
    assert 'startCameraRecording(new File(currentSessionDir, "camera.mp4"))' in source
    assert "stopCameraRecording()" in source
    assert "private void startCameraRecording(File outputFile)" in source
    assert "new FileOutputOptions.Builder(outputFile).build()" in source
    assert "activeCameraRecording = videoCapture.getOutput()" in source


def test_activity_marks_android_camera_runtime_in_session_metadata_after_finalize():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "import org.json.JSONObject;" in source
    assert "private File activeCameraOutputFile;" in source
    assert "activeCameraOutputFile = outputFile;" in source
    assert "writeAndroidCameraMetadata(true, null)" in source
    assert 'metadata.put("camera_enabled", true)' in source
    assert 'metadata.put("video_saved", videoSaved)' in source
    assert 'metadata.put("android_camera_runtime", androidCamera)' in source
    assert "private String cameraBackend = \"auto\";" in source
    assert 'androidCamera.put("backend", "CameraX")' in source
    assert 'androidCamera.put("requested_backend", cameraBackend)' in source
    assert 'androidCamera.put("video_path", activeCameraOutputFile.getAbsolutePath())' in source
    assert 'androidCamera.put("video_saved", videoSaved)' in source
    assert 'androidCamera.put("requested_width", cameraWidth)' in source
    assert 'androidCamera.put("requested_height", cameraHeight)' in source
    assert 'androidCamera.put("quality", androidCameraQuality().toString())' in source


def test_activity_maps_source_camera_size_to_camerax_recording_quality():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "private int cameraWidth = 1280;" in source
    assert "private int cameraHeight = 720;" in source
    assert 'cameraWidth = intExtra("camera_width", defaultCameraWidth(), "camera_width", "camera-width")' in source
    assert 'cameraHeight = intExtra("camera_height", defaultCameraHeight(), "camera_height", "camera-height")' in source
    assert "private int defaultCameraWidth()" in source
    assert 'return "blink".equals(detectorMode) ? 640 : 1280;' in source
    assert "private int defaultCameraHeight()" in source
    assert 'return "blink".equals(detectorMode) ? 480 : 720;' in source
    assert ".setQualitySelector(QualitySelector.from(androidCameraQuality()))" in source
    assert "private Quality androidCameraQuality()" in source
    assert "int longEdge = Math.max(cameraWidth, cameraHeight)" in source
    assert "return Quality.FHD" in source
    assert "return Quality.HD" in source
    assert "return Quality.SD" in source


def test_activity_maps_source_camera_index_to_camerax_camera_id():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "import androidx.camera.camera2.interop.Camera2CameraInfo;" in source
    assert "private int cameraIndex = 0;" in source
    assert "private boolean cameraIndexRequested = false;" in source
    assert "private String selectedCameraId = \"\";" in source
    assert 'cameraIndexRequested = hasAnyExtra("camera_index", "camera-index")' in source
    assert 'cameraIndex = intExtra("camera_index", 0, "camera_index", "camera-index")' in source
    assert "cameraProvider.bindToLifecycle(" in source
    assert "androidCameraSelector(cameraProvider)" in source
    assert "private CameraSelector androidCameraSelector(ProcessCameraProvider cameraProvider)" in source
    assert "if (!cameraIndexRequested) {" in source
    assert 'selectedCameraId = "front";' in source
    assert "return CameraSelector.DEFAULT_FRONT_CAMERA;" in source[source.index("if (!cameraIndexRequested) {") :]
    assert "String requestedCameraId = String.valueOf(cameraIndex)" in source
    assert "Camera2CameraInfo.from(cameraInfo).getCameraId()" in source
    assert "selectedCameraId = requestedCameraId" in source
    assert "return CameraSelector.DEFAULT_FRONT_CAMERA" in source
    assert 'androidCamera.put("requested_index", cameraIndex)' in source
    assert 'androidCamera.put("selected_camera_id", selectedCameraId)' in source


def test_activity_maps_source_camera_fps_to_camerax_target_frame_rate():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "import android.util.Range;" in source
    assert "private float cameraFps = 30.0f;" in source
    assert 'cameraFps = floatExtra("camera_fps", 30.0f, "camera_fps", "camera-fps")' in source
    assert "new VideoCapture.Builder<>(recorder)" in source
    assert ".setTargetFrameRate(androidCameraFrameRate())" in source
    assert "private Range<Integer> androidCameraFrameRate()" in source
    assert "int fps = Math.max(1, Math.round(cameraFps))" in source
    assert "return new Range<>(fps, fps)" in source
    assert 'androidCamera.put("requested_fps", cameraFps)' in source
    assert 'androidCamera.put("target_frame_rate", androidCameraFrameRate().toString())' in source


def test_activity_implements_source_list_cameras_on_android_without_starting_session():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "private boolean listCameras = false;" in source
    assert "private int cameraProbeCount = 5;" in source
    assert 'listCameras = booleanExtra("list_cameras", false, "list_cameras", "list-cameras")' in source
    assert 'cameraProbeCount = intExtra("camera_probe_count", 5, "camera_probe_count", "camera-probe-count")' in source
    assert "if (listCameras) {" in source
    assert "listAndroidCameras();" in source
    assert "return;" in source[source.index("if (listCameras) {") : source.index("if (autoStart) {")]
    list_cameras_branch = source[source.index("if (listCameras) {") : source.index("if (autoStart) {")]
    assert "toggleButton.setEnabled(false);" in list_cameras_branch
    assert "toggleButton.setText(\"Start\");" in list_cameras_branch
    assert "setMarkerButtonsEnabled(false);" in list_cameras_branch
    assert "keepScreenOn(false);" in list_cameras_branch
    assert "private void listAndroidCameras()" in source
    assert "ProcessCameraProvider.getInstance(this)" in source
    assert "cameraProvider.getAvailableCameraInfos()" in source
    assert "Camera2CameraInfo.from(cameraInfo).getCameraId()" in source
    assert "setStatus(\"Cameras\", cameraList.toString())" in source
    assert "Log.i(TAG, \"camera probe \" + cameraList)" in source


def test_activity_ignores_late_list_cameras_callback_after_lifecycle_stop():
    source = JAVA_FILE.read_text(encoding="utf-8")
    list_index = source.index("private void listAndroidCameras()")
    toggle_index = source.index("private void onToggleClicked")
    list_body = source[list_index:toggle_index]
    provider_index = list_body.index("ProcessCameraProvider cameraProvider = cameraProviderFuture.get();")

    assert "!lifecycleRegistry.getCurrentState().isAtLeast(Lifecycle.State.STARTED)" in list_body[:provider_index]
    assert "return;" in list_body[:provider_index]


def test_activity_exposes_android_visual_ear_bridge_without_reimplementing_labeler():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "private boolean recordAndroidVisualEar(" in source
    assert "engine.callAttr(" in source
    assert '"record_android_visual_ear"' in source
    assert "new Kwarg(\"time_s\", timeS)" in source
    assert "new Kwarg(\"face_present\", facePresent)" in source
    assert "new Kwarg(\"left_ear\", leftEar)" in source
    assert "new Kwarg(\"right_ear\", rightEar)" in source
    assert "VisualBlinkLabeler" not in source


def test_activity_exposes_android_visual_landmark_bridge_without_reimplementing_ear_formula():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "private boolean recordAndroidVisualLandmarks(" in source
    assert '"record_android_visual_landmarks"' in source
    assert "new Kwarg(\"time_s\", timeS)" in source
    assert "new Kwarg(\"face_present\", facePresent)" in source
    assert "new Kwarg(\"flat_landmark_xy\", flatLandmarkXy)" in source
    assert "EAR_LEFT_EYE_IDXS" not in source
    assert "EAR_RIGHT_EYE_IDXS" not in source
    assert "calculateEar" not in source


def test_activity_binds_camerax_image_analysis_for_visual_runtime_frames():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "import androidx.camera.core.ImageAnalysis;" in source
    assert "import androidx.camera.core.ImageProxy;" in source
    assert "import androidx.camera.core.Preview;" in source
    assert "import androidx.camera.view.PreviewView;" in source
    assert "import android.widget.FrameLayout;" in source
    assert "import java.util.concurrent.ExecutorService;" in source
    assert "import java.util.concurrent.Executors;" in source
    assert "private ImageAnalysis imageAnalysis;" in source
    assert "private PreviewView cameraPreviewView;" in source
    assert "private FaceOverlayView faceOverlayView;" in source
    assert "private TextView visualStatusView;" in source
    assert "private TextView visualFeedbackView;" in source
    assert "private long lastVisualBlinkFeedbackMs = 0L;" in source
    assert "private final ExecutorService cameraAnalysisExecutor = Executors.newSingleThreadExecutor();" in source
    assert "private boolean androidVisualLabelsEnabled = false;" in source
    assert "androidVisualLabelsEnabled = shouldRecordVisualLabels(noVisualLabels)" in source
    assert "private boolean shouldRecordVisualLabels(boolean noVisualLabels)" in source
    assert 'return "blink".equals(detectorMode) && cameraRequestedByIntent && !noVisualLabels;' in source
    assert "imageAnalysis = new ImageAnalysis.Builder()" in source
    assert "cameraPreviewView = new PreviewView(this);" in source
    assert "faceOverlayView = new FaceOverlayView(this);" in source
    assert "visualFeedbackView = new TextView(this);" in source
    assert '"视觉状态 Visual: waiting"' in source
    assert "visualStatusView = new TextView(this);" in source
    assert "preview.setSurfaceProvider(cameraPreviewView.getSurfaceProvider());" in source
    assert "if (androidVisualLabelsEnabled) {" in source[source.index("private void startCameraRecording") :]
    assert ".setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)" in source
    assert "imageAnalysis.setAnalyzer(cameraAnalysisExecutor, this::analyzeCameraFrame)" in source
    assert "this::analyzeCameraFrame" in source
    assert "private void analyzeCameraFrame(ImageProxy image)" in source
    assert "image.getImageInfo().getTimestamp()" in source
    assert "int rotationDegrees = image.getImageInfo().getRotationDegrees();" in source
    assert "visualFrameRotationDegrees = rotationDegrees;" in source
    assert "image.close()" in source
    assert "cameraProvider.bindToLifecycle(" in source
    assert "videoCapture," in source
    assert "preview," in source
    assert "imageAnalysis)" in source
    assert "enableAndroidVisualRuntime()" in source[source.index("cameraProvider.bindToLifecycle(this, selector, preview, videoCapture, imageAnalysis)") :]


def test_activity_overlays_face_landmarks_eye_contours_and_visual_status_like_reference_app():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "private static class FaceOverlayView extends View" in source
    assert "private static final int[] LEFT_EYE_CONTOUR" in source
    assert "private static final int[] RIGHT_EYE_CONTOUR" in source
    assert "void setFaceLandmarks(" in source
    assert "void clearFace()" in source
    assert "void setEyesClosed(boolean closed)" in source
    assert "faceOverlayView.setEyesClosed(visualClosed);" in source
    assert "canvas.drawCircle(cx, cy, 2.0f, landmarkPaint)" in source
    assert "drawEyeContour(canvas, face, LEFT_EYE_CONTOUR" in source
    assert "drawEyeContour(canvas, face, RIGHT_EYE_CONTOUR" in source
    assert "private float mapX(" in source
    assert "private float mapY(" in source
    assert "needsSwap ? ny * imgW : nx * imgW" in source
    assert "needsSwap ? (1.0f - nx) * imgH : ny * imgH" in source
    assert "private void updateVisualStatus(" in source
    assert '"EYES CLOSED"' in source
    assert '"EYES OPEN"' in source
    assert '"视觉眨眼 Visual blink"' in source
    assert '"FACE NOT FOUND"' in source
    set_landmarks_body = source[source.index("faceOverlayView.setFaceLandmarks(") :]
    assert "ignoredImage.getHeight()" in set_landmarks_body
    assert "ignoredImage.getWidth()" in set_landmarks_body
    assert "visualFrameRotationDegrees" in set_landmarks_body
    assert "updateVisualStatus(true, Double.NaN, visualBlinkCount);" in source
    assert '"FACE FOUND  visual %d"' in source
    assert 'PyObject state = engine.callAttr(\n                    "record_android_visual_landmarks"' in source
    assert 'double meanEar = optionalDoubleValue(state, "mean_ear", 0.0);' in source
    assert 'boolean visualClosed = optionalBooleanValue(state, "is_closed", false);' in source
    assert "showVisualBlinkFeedback();" in source
    assert 'visualFeedbackView.setText("视觉眨眼 Visual blink");' in source
    assert "faceOverlayView.clearFace();" in source


def test_activity_enables_python_visual_runtime_only_after_camerax_analysis_is_bound():
    source = JAVA_FILE.read_text(encoding="utf-8")
    start_camera_body = source[source.index("private void startCameraRecording") : source.index("private void analyzeCameraFrame")]

    assert "private void enableAndroidVisualRuntime()" in source
    assert 'engine.callAttr("enable_android_visual_runtime")' in source
    assert "cameraProvider.bindToLifecycle(this, selector, preview, videoCapture, imageAnalysis);" in start_camera_body
    bind_index = start_camera_body.index("cameraProvider.bindToLifecycle(this, selector, preview, videoCapture, imageAnalysis);")
    enable_index = start_camera_body.index("enableAndroidVisualRuntime()")
    assert bind_index < enable_index
    assert "enableAndroidVisualRuntime()" not in start_camera_body[
        start_camera_body.index("cameraProvider.bindToLifecycle(this, selector, videoCapture);") :
    ]


def test_activity_releases_mediapipe_face_landmarker_runtime_on_camera_shutdown_paths():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "private void closeAndroidVisualRuntime()" in source
    start_index = source.index("private void startCameraRecording")
    analyze_index = source.index("private void analyzeCameraFrame")
    finalize_index = source.index("private void handleVideoRecordEvent")
    stop_index = source.index("private void stopCameraRecording")
    quality_index = source.index("private Quality androidCameraQuality")
    close_visual_index = source.index("private void closeAndroidVisualRuntime")
    start_body = source[start_index:analyze_index]
    finalize_body = source[finalize_index:stop_index]
    stop_body = source[stop_index:quality_index]
    close_visual_body = source[close_visual_index:quality_index]

    assert "closeAndroidVisualRuntime();" in start_body
    assert "closeAndroidVisualRuntime();" in finalize_body
    assert "closeAndroidVisualRuntime();" in stop_body
    assert "imageAnalysis.clearAnalyzer();" in close_visual_body
    assert "faceLandmarker.close();" in close_visual_body
    assert "faceLandmarker = null;" in close_visual_body
    assert "imageAnalysis = null;" in close_visual_body
    assert "faceMeshInFlight.set(false);" in close_visual_body


def test_activity_shuts_down_camera_analysis_executor_on_destroy():
    source = JAVA_FILE.read_text(encoding="utf-8")
    destroy_body = source[source.index("protected void onDestroy()") : source.index("protected void onNewIntent")]

    assert "cameraAnalysisExecutor.shutdown();" in destroy_body


def test_activity_releases_mediapipe_face_landmarker_runtime_when_camera_start_fails():
    source = JAVA_FILE.read_text(encoding="utf-8")
    start_index = source.index("private void startCameraRecording")
    analyze_index = source.index("private void analyzeCameraFrame")
    start_body = source[start_index:analyze_index]
    catch_body = start_body[start_body.index("} catch (Exception ex) {") :]

    assert "closeAndroidVisualRuntime();" in catch_body
    assert catch_body.index("closeAndroidVisualRuntime();") < catch_body.index(
        'pendingCameraRuntimeError = "camera_start_error:" + ex.getMessage();'
    )


def test_activity_does_not_start_late_camerax_provider_after_session_stopped():
    source = JAVA_FILE.read_text(encoding="utf-8")
    start_index = source.index("private void startCameraRecording")
    analyze_index = source.index("private void analyzeCameraFrame")
    start_body = source[start_index:analyze_index]
    listener_body = start_body[start_body.index("cameraProviderFuture.addListener(() -> {") :]
    provider_index = listener_body.index("ProcessCameraProvider cameraProvider = cameraProviderFuture.get();")

    assert "if (!running.get() || !pythonSessionActive) {" in listener_body[:provider_index]
    assert "closeAndroidVisualRuntime();" in listener_body[:provider_index]
    assert "return;" in listener_body[:provider_index]


def test_activity_does_not_start_late_camerax_provider_after_session_changed():
    source = JAVA_FILE.read_text(encoding="utf-8")
    start_index = source.index("private void startCameraRecording")
    analyze_index = source.index("private void analyzeCameraFrame")
    start_body = source[start_index:analyze_index]
    listener_body = start_body[start_body.index("cameraProviderFuture.addListener(() -> {") :]
    provider_index = listener_body.index("ProcessCameraProvider cameraProvider = cameraProviderFuture.get();")

    assert "String cameraSessionDir = currentSessionDir;" in start_body
    assert start_body.index("String cameraSessionDir = currentSessionDir;") < start_body.index(
        "cameraProviderFuture.addListener(() -> {"
    )
    assert "activeCameraSessionDir = cameraSessionDir;" in start_body
    assert "if (!isCurrentCameraRecordingSession(cameraSessionDir, outputFile)) {" in listener_body[:provider_index]
    assert "closeAndroidVisualRuntime();" in listener_body[:provider_index]
    assert "return;" in listener_body[:provider_index]
    assert "private boolean isCurrentCameraRecordingSession(String sessionDir, File outputFile)" in source


def test_activity_marks_camera_frame_analysis_status_without_claiming_landmarks():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "private boolean androidFrameAnalysisBound = false;" in source
    assert "androidFrameAnalysisBound = false;" in source[source.index("private void startCameraRecording") :]
    assert "androidFrameAnalysisBound = true;" in source[source.index("cameraProvider.bindToLifecycle(this, selector, preview, videoCapture, imageAnalysis);") :]
    assert 'androidCamera.put("frame_analysis_enabled", androidFrameAnalysisBound)' in source
    assert 'androidCamera.put("frame_analysis_enabled", androidVisualLabelsEnabled && imageAnalysis != null)' not in source
    assert 'androidCamera.put("landmark_provider", androidVisualLabelsEnabled ? "MediaPipeFaceLandmarker" : "none")' in source
    assert 'androidCamera.put("visual_labels_source", androidVisualLabelsEnabled ? "record_android_visual_landmarks" : "not_connected")' in source
    assert 'androidCamera.put("visual_labels_recorded", visualLabelsRecorded)' in source
    assert 'androidCamera.put("face_mesh_frames_analyzed", faceMeshFramesAnalyzed)' in source


def test_activity_runs_mediapipe_face_landmarker_and_passes_landmarks_to_python():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "import android.graphics.Bitmap;" in source
    assert "import com.google.mlkit.vision.common.InputImage;" not in source
    assert "import com.google.mediapipe.framework.image.BitmapImageBuilder;" in source
    assert "import com.google.mediapipe.framework.image.MPImage;" in source
    assert "import com.google.mediapipe.tasks.core.BaseOptions;" in source
    assert "import com.google.mediapipe.tasks.core.Delegate;" in source
    assert "import com.google.mediapipe.tasks.vision.core.RunningMode;" in source
    assert "import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarker;" in source
    assert "import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarkerResult;" in source
    assert "private FaceLandmarker faceLandmarker;" in source
    assert "private final AtomicBoolean faceMeshInFlight = new AtomicBoolean(false);" in source
    assert ".setModelAssetPath(\"face_landmarker.task\")" in source
    assert ".setDelegate(Delegate.CPU)" in source
    assert ".setRunningMode(RunningMode.LIVE_STREAM)" in source
    assert "FaceLandmarker.createFromOptions(this, options)" in source
    assert "new BitmapImageBuilder(bitmap).build()" in source
    assert "faceLandmarker.detectAsync(mpImage, frameTimeMs)" in source
    assert "private void handleFaceLandmarkerResult(" in source
    assert "result.faceLandmarks()" in source
    assert "landmark.x()" in source
    assert "landmark.y()" in source
    assert "recordAndroidVisualLandmarks(timeS, true, flatLandmarkXy)" in source
    assert "visualLabelsRecorded++" in source
    assert "faceMeshInFlight.set(false)" in source


def test_activity_records_no_face_visual_state_like_source_runtime():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "if (recordAndroidVisualEar(timeS, false, 0.0, 0.0)) {" in source
    assert "visualLabelsRecorded++" in source[source.index("if (result == null || result.faceLandmarks().isEmpty())") :]


def test_activity_uses_session_relative_time_for_visual_labels():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "private long sessionStartedAtNs = -1L;" in source
    assert "sessionStartedAtNs = System.nanoTime();" in source[source.index("private void startDetection()") :]
    assert "sessionStartedAtNs = -1L;" in source[source.index("private void resetAndroidCameraSessionState") :]
    assert "faceMeshFramesAnalyzed = 0;" in source[source.index("private void startCameraRecording") :]
    assert "visualLabelsRecorded = 0;" in source[source.index("private void startCameraRecording") :]
    assert "double timeS = visualFrameTimeS();" in source
    assert "private double visualFrameTimeS()" in source
    assert "return (System.nanoTime() - sessionStartedAtNs) / 1_000_000_000.0;" in source


def test_activity_counts_visual_labels_only_after_python_write_success():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "private boolean recordAndroidVisualEar(" in source
    assert "private boolean recordAndroidVisualLandmarks(" in source
    assert "return true;" in source[source.index("private boolean recordAndroidVisualEar(") :]
    assert "return false;" in source[source.index("private boolean recordAndroidVisualEar(") :]
    assert "if (recordAndroidVisualLandmarks(timeS, true, flatLandmarkXy)) {" in source


def test_activity_marks_visual_blink_events_on_acoustic_chart():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "private boolean recordAndroidVisualEar(" in source
    assert 'PyObject state = engine.callAttr(' in source[source.index("private boolean recordAndroidVisualEar(") :]
    assert 'boolean visualBlink = optionalBooleanValue(state, "is_blink_event", false);' in source
    assert "if (visualBlink) {" in source[source.index("private boolean recordAndroidVisualEar(") :]
    assert "runOnUiThread(() -> acousticVisualizationView.addVisualBlink(timeS));" in source
    assert "private final boolean[] visualBlinkHistory = new boolean[MAX_SAMPLES];" in source
    assert "void addVisualBlink(double timeS)" in source
    assert "int index = nearestSampleIndexForTime(timeS);" in source
    assert "private int nearestSampleIndexForTime(double timeS)" in source
    assert "drawVisualBlinks(canvas, left, top, right, bottom);" in source
    assert "private void drawVisualBlinks(" in source
    assert 'drawLegendItem(canvas, x, 24.0f, Color.rgb(82, 151, 255), "声学分数 Score");' in source
    assert 'drawLegendItem(canvas, x, 42.0f, Color.rgb(156, 114, 255), "FMCW分数 FMCW");' in source
    assert 'drawLegendItem(canvas, x, 60.0f, Color.rgb(252, 184, 75), "声学阈值 Threshold");' in source
    assert 'drawLegendItem(canvas, x, 78.0f, Color.rgb(98, 207, 158), "运动能量 Motion");' in source
    assert 'drawLegendItem(canvas, x, 96.0f, Color.rgb(255, 64, 160), "视觉眨眼 Visual");' in source
