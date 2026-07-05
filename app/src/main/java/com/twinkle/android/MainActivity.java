package com.twinkle.android;

import android.Manifest;
import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.media.AudioDeviceInfo;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioRecord;
import android.media.AudioTrack;
import android.media.MediaRecorder;
import android.os.Bundle;
import android.util.Log;
import android.util.Range;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.chaquo.python.Kwarg;
import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import androidx.annotation.NonNull;
import androidx.camera.camera2.interop.Camera2CameraInfo;
import androidx.camera.core.CameraSelector;
import androidx.camera.core.ImageAnalysis;
import androidx.camera.core.ImageProxy;
import androidx.camera.core.Preview;
import androidx.camera.lifecycle.ProcessCameraProvider;
import androidx.camera.view.PreviewView;
import androidx.camera.video.FileOutputOptions;
import androidx.camera.video.Quality;
import androidx.camera.video.QualitySelector;
import androidx.camera.video.Recorder;
import androidx.camera.video.Recording;
import androidx.camera.video.VideoCapture;
import androidx.camera.video.VideoRecordEvent;
import androidx.core.content.ContextCompat;
import androidx.lifecycle.Lifecycle;
import androidx.lifecycle.LifecycleOwner;
import androidx.lifecycle.LifecycleRegistry;

import com.google.common.util.concurrent.ListenableFuture;
import com.google.mediapipe.framework.image.BitmapImageBuilder;
import com.google.mediapipe.framework.image.MPImage;
import com.google.mediapipe.tasks.components.containers.NormalizedLandmark;
import com.google.mediapipe.tasks.core.BaseOptions;
import com.google.mediapipe.tasks.core.Delegate;
import com.google.mediapipe.tasks.vision.core.RunningMode;
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarker;
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarkerResult;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

import org.json.JSONObject;

public class MainActivity extends Activity implements LifecycleOwner {
    private static final String TAG = "TwinkleAndroid";
    private static final int REQUEST_RECORD_AUDIO = 1001;
    private static final int REQUEST_RUNTIME_PERMISSIONS = 1002;
    private static final int DEFAULT_SAMPLE_RATE = 48_000;
    private static final int DEFAULT_CHUNK_SIZE = 1_024;
    private static final int SILENT_INPUT_FALLBACK_CHUNKS = 3;

    private TextView statusView;
    private TextView detailView;
    private Button toggleButton;
    private Button blinkMarkerButton;
    private Button largeMotionMarkerButton;
    private Button markerButton;
    private AcousticBlinkVisualizationView acousticVisualizationView;
    private final AtomicBoolean running = new AtomicBoolean(false);
    private Thread audioThread;
    private PyObject engine;
    private String currentSessionDir = "";
    private final LifecycleRegistry lifecycleRegistry = new LifecycleRegistry(this);
    private volatile String audioLoopShutdownReason = "audio_loop_stopped";
    private volatile boolean pythonSessionActive = false;
    private int sampleRate = DEFAULT_SAMPLE_RATE;
    private int chunkSize = DEFAULT_CHUNK_SIZE;
    private int silentInputChunks = 0;
    private float maxDurationS = -1.0f;
    private String detectorMode = "blink";
    private int requestedInputDeviceId = -1;
    private int requestedOutputDeviceId = -1;
    private String activeAudioInputSource = "";
    private int cameraIndex = 0;
    private boolean cameraIndexRequested = false;
    private int cameraWidth = 1280;
    private int cameraHeight = 720;
    private float cameraFps = 30.0f;
    private String cameraBackend = "auto";
    private boolean listCameras = false;
    private int cameraProbeCount = 5;
    private String selectedCameraId = "";
    private boolean cameraRequestedByIntent = true;
    private boolean androidCameraRuntimeEnabled = false;
    private boolean androidVisualLabelsEnabled = false;
    private VideoCapture<Recorder> videoCapture;
    private ImageAnalysis imageAnalysis;
    private PreviewView cameraPreviewView;
    private FaceOverlayView faceOverlayView;
    private TextView visualStatusView;
    private TextView visualFeedbackView;
    private long lastVisualBlinkFeedbackMs = 0L;
    private final ExecutorService cameraAnalysisExecutor = Executors.newSingleThreadExecutor();
    private Recording activeCameraRecording;
    private boolean activeCameraStopRequested = false;
    private File activeCameraOutputFile;
    private String activeCameraSessionDir = "";
    private Boolean pendingCameraVideoSaved;
    private String pendingCameraRuntimeError;
    private FaceLandmarker faceLandmarker;
    private final AtomicBoolean faceMeshInFlight = new AtomicBoolean(false);
    private boolean androidFrameAnalysisBound = false;
    private int faceMeshFramesAnalyzed = 0;
    private int visualLabelsRecorded = 0;
    private int visualBlinkCount = 0;
    private volatile int visualFrameRotationDegrees = 0;
    private long sessionStartedAtNs = -1L;

    @NonNull
    @Override
    public Lifecycle getLifecycle() {
        return lifecycleRegistry;
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_CREATE);
        Log.i(TAG, "onCreate");
        buildUi();
        ensureRuntimePermissions();
    }

    @Override
    protected void onStart() {
        super.onStart();
        lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_START);
    }

    @Override
    protected void onResume() {
        super.onResume();
        lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_RESUME);
    }

    @Override
    protected void onPause() {
        lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_PAUSE);
        super.onPause();
    }

    @Override
    protected void onStop() {
        if (running.get()) {
            stopDetection("android_activity_stopped");
        }
        lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_STOP);
        super.onStop();
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        Log.i(TAG, "onRequestPermissionsResult requestCode=" + requestCode);
        if ((requestCode == REQUEST_RECORD_AUDIO || requestCode == REQUEST_RUNTIME_PERMISSIONS)
                && hasRequiredRuntimePermissions()) {
            initializePython();
        } else {
            setStatus("Permission denied", "Grant microphone and camera permissions to run the requested session.");
            running.set(false);
            toggleButton.setEnabled(false);
            toggleButton.setText("Start");
            setMarkerButtonsEnabled(false);
            keepScreenOn(false);
        }
    }

    @Override
    protected void onDestroy() {
        Log.i(TAG, "onDestroy");
        stopDetection("android_activity_destroyed");
        cameraAnalysisExecutor.shutdown();
        lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_DESTROY);
        super.onDestroy();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        Log.i(TAG, "onNewIntent");
        stopDetection("android_new_intent");
        setIntent(intent);
        ensureRuntimePermissions();
    }

    private void ensureRuntimePermissions() {
        androidCameraRuntimeEnabled = booleanExtra("android_camera_runtime_enabled", false, "android_camera_runtime_enabled", "android-camera-runtime-enabled");
        listCameras = booleanExtra("list_cameras", false, "list_cameras", "list-cameras");
        boolean noCamera = booleanExtra("no_camera", false, "no_camera", "no-camera");
        boolean blinkModeRequested = "blink".equals(choiceExtra("mode", "blink", new String[]{"wave", "blink"}));
        cameraRequestedByIntent = (androidCameraRuntimeEnabled || listCameras || blinkModeRequested) && !noCamera;
        androidCameraRuntimeEnabled = androidCameraRuntimeEnabled || (blinkModeRequested && !noCamera);
        ArrayList<String> permissions = new ArrayList<>();
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            permissions.add(Manifest.permission.RECORD_AUDIO);
        }
        if (cameraRequestedByIntent
                && checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            permissions.add(Manifest.permission.CAMERA);
        }
        if (permissions.isEmpty()) {
            initializePython();
            return;
        }
        requestPermissions(permissions.toArray(new String[0]), REQUEST_RUNTIME_PERMISSIONS);
    }

    private boolean hasRequiredRuntimePermissions() {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            return false;
        }
        return !cameraRequestedByIntent
                || checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED;
    }

    private void buildUi() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setGravity(Gravity.CENTER_HORIZONTAL);
        int padding = dp(20);
        root.setPadding(padding, padding, padding, padding);

        statusView = new TextView(this);
        statusView.setTextSize(24);
        statusView.setText("Initializing");
        root.addView(statusView, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT));

        detailView = new TextView(this);
        detailView.setTextSize(15);
        detailView.setText("Preparing Python engine");
        detailView.setPadding(0, dp(12), 0, dp(20));
        root.addView(detailView, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT));

        visualFeedbackView = new TextView(this);
        visualFeedbackView.setText("视觉状态 Visual: waiting");
        visualFeedbackView.setTextSize(18);
        visualFeedbackView.setTextColor(Color.rgb(120, 128, 138));
        visualFeedbackView.setPadding(0, 0, 0, dp(10));
        root.addView(visualFeedbackView, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT));

        acousticVisualizationView = new AcousticBlinkVisualizationView(this);
        LinearLayout.LayoutParams visualizationParams = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                dp(180));
        visualizationParams.setMargins(0, 0, 0, dp(14));
        root.addView(acousticVisualizationView, visualizationParams);

        cameraPreviewView = new PreviewView(this);
        cameraPreviewView.setScaleType(PreviewView.ScaleType.FIT_CENTER);
        faceOverlayView = new FaceOverlayView(this);
        visualStatusView = new TextView(this);
        visualStatusView.setText("FACE NOT FOUND");
        visualStatusView.setTextColor(Color.rgb(255, 212, 96));
        visualStatusView.setTextSize(16);
        visualStatusView.setPadding(dp(10), dp(6), dp(10), dp(6));
        visualStatusView.setBackgroundColor(Color.argb(150, 0, 0, 0));
        FrameLayout previewFrame = new FrameLayout(this);
        previewFrame.addView(cameraPreviewView, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT));
        previewFrame.addView(faceOverlayView, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT));
        FrameLayout.LayoutParams statusParams = new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.WRAP_CONTENT,
                FrameLayout.LayoutParams.WRAP_CONTENT,
                Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL);
        statusParams.setMargins(0, 0, 0, dp(8));
        previewFrame.addView(visualStatusView, statusParams);
        LinearLayout.LayoutParams previewParams = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                dp(180));
        previewParams.setMargins(0, 0, 0, dp(14));
        root.addView(previewFrame, previewParams);

        toggleButton = new Button(this);
        toggleButton.setText("Start");
        toggleButton.setEnabled(false);
        toggleButton.setOnClickListener(this::onToggleClicked);
        root.addView(toggleButton, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT));

        LinearLayout markerRow = new LinearLayout(this);
        markerRow.setOrientation(LinearLayout.HORIZONTAL);
        markerRow.setGravity(Gravity.CENTER_HORIZONTAL);
        markerRow.setPadding(0, dp(12), 0, 0);

        blinkMarkerButton = buildMarkerButton("Blink", () -> writeManualMarker("blink", "b"));
        largeMotionMarkerButton = buildMarkerButton("Motion", () -> writeManualMarker("large_motion", "w"));
        markerButton = buildMarkerButton("Marker", () -> writeManualMarker("manual", "m"));
        markerRow.addView(blinkMarkerButton, markerLayoutParams());
        markerRow.addView(largeMotionMarkerButton, markerLayoutParams());
        markerRow.addView(markerButton, markerLayoutParams());
        root.addView(markerRow, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT));

        setContentView(root);
    }

    private Button buildMarkerButton(String text, Runnable action) {
        Button button = new Button(this);
        button.setText(text);
        button.setEnabled(false);
        button.setOnClickListener(ignored -> action.run());
        return button;
    }

    private LinearLayout.LayoutParams markerLayoutParams() {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                0,
                LinearLayout.LayoutParams.WRAP_CONTENT,
                1.0f);
        params.setMargins(dp(3), 0, dp(3), 0);
        return params;
    }

    private void initializePython() {
        Log.i(TAG, "initializePython start");
        if (!Python.isStarted()) {
            Python.start(new AndroidPlatform(this));
        }
        String mode = choiceExtra("mode", "blink", new String[]{"wave", "blink"});
        detectorMode = mode;
        String blinkMethod = choiceExtra("blink_method", "twinkle", new String[]{"old_twinkle", "blinklistener", "bump", "twinkle", "shape", "motion", "pulse", "hybridpulse", "hybridcluster", "highrecall", "neural", "nerual", "both"}, "blink_method", "blink-method");
        String signalMode = choiceExtra("signal_mode", "uao_pulse", new String[]{"tone", "fmcw", "uao_pulse"}, "signal_mode", "signal-mode");
        sampleRate = intExtra("sample_rate", DEFAULT_SAMPLE_RATE, "sample_rate", "sample-rate");
        maxDurationS = floatExtra("duration_s", -1.0f, "duration");
        float toneHz = floatExtra("frequency", 18_500.0f);
        float amplitude = floatExtra("amplitude", 0.12f);
        int inputDevice = intExtra("input_device", -1, "input_device", "input-device");
        int outputDevice = intExtra("output_device", -1, "output_device", "output-device");
        requestedInputDeviceId = inputDevice;
        requestedOutputDeviceId = outputDevice;
        cameraIndexRequested = hasAnyExtra("camera_index", "camera-index");
        cameraIndex = intExtra("camera_index", 0, "camera_index", "camera-index");
        cameraBackend = choiceExtra("camera_backend", "auto", new String[]{"auto", "any", "avfoundation"}, "camera_backend", "camera-backend");
        cameraWidth = intExtra("camera_width", defaultCameraWidth(), "camera_width", "camera-width");
        cameraHeight = intExtra("camera_height", defaultCameraHeight(), "camera_height", "camera-height");
        cameraFps = floatExtra("camera_fps", 30.0f, "camera_fps", "camera-fps");
        listCameras = booleanExtra("list_cameras", false, "list_cameras", "list-cameras");
        cameraProbeCount = intExtra("camera_probe_count", 5, "camera_probe_count", "camera-probe-count");
        float visualEarThreshold = floatExtra("visual_ear_threshold", 0.22f, "visual_ear_threshold", "visual-ear-threshold");
        int visualConsecutiveFrames = intExtra("visual_consecutive_frames", 3, "visual_consecutive_frames", "visual-consecutive-frames");
        float visualMinDetectionConfidence = floatExtra("visual_min_detection_confidence", 0.5f, "visual_min_detection_confidence", "visual-min-detection-confidence");
        float visualMinTrackingConfidence = floatExtra("visual_min_tracking_confidence", 0.5f, "visual_min_tracking_confidence", "visual-min-tracking-confidence");
        float fmcwFreqLow = floatExtra("fmcw_freq_low", 17_000.0f, "fmcw_freq_low", "fmcw-freq-low");
        float fmcwFreqHigh = floatExtra("fmcw_freq_high", 23_000.0f, "fmcw_freq_high", "fmcw-freq-high");
        float fmcwChirpDuration = floatExtra("fmcw_chirp_duration", 0.05f, "fmcw_chirp_duration", "fmcw-chirp-duration");
        float uaoPulseFreqLow = floatExtra("uao_pulse_freq_low", 17_000.0f, "uao_pulse_freq_low", "uao-pulse-freq-low");
        float uaoPulseFreqHigh = floatExtra("uao_pulse_freq_high", 23_000.0f, "uao_pulse_freq_high", "uao-pulse-freq-high");
        int uaoPulseChirpSamples = intExtra("uao_pulse_chirp_samples", 480, "uao_pulse_chirp_samples", "uao-pulse-chirp-samples");
        int uaoPulseIntervalSamples = intExtra("uao_pulse_interval_samples", 2000, "uao_pulse_interval_samples", "uao-pulse-interval-samples");
        int uaoPulseAnalysisSamples = intExtra("uao_pulse_analysis_samples", 1040, "uao_pulse_analysis_samples", "uao-pulse-analysis-samples");
        chunkSize = resolveChunkSize(signalMode, sampleRate, fmcwChirpDuration, uaoPulseIntervalSamples);
        float fmcwLowpassCutoff = floatExtra("fmcw_lowpass_cutoff", 5_000.0f, "fmcw_lowpass_cutoff", "fmcw-lowpass-cutoff");
        int fmcwRangeBin = intExtra("fmcw_range_bin", 15, "fmcw_range_bin", "fmcw-range-bin");
        float fmcwMotionAmplitudeFloor = floatExtra("fmcw_motion_amplitude_floor", 0.02f, "fmcw_motion_amplitude_floor", "fmcw-motion-amplitude-floor");
        String fmcwEmission = choiceExtra("fmcw_emission", "linear", new String[]{"linear", "linear_tukey", "cw_fmcw_hybrid", "triangle"}, "fmcw_emission", "fmcw-emission");
        int waveHistorySize = intExtra("wave_history_size", 120);
        int waveMinHistory = intExtra("wave_min_history", 20);
        float waveThresholdK = floatExtra("wave_threshold_k", 8.0f, "threshold_k", "threshold-k");
        float waveMinEnergy = floatExtra("wave_min_energy", 0.015f, "min_energy", "min-energy");
        float waveRefractoryS = floatExtra("wave_refractory_s", 0.9f);
        float waveBaselineFreezeS = floatExtra("wave_baseline_freeze_s", 1.0f);
        float waveDetectionHoldS = floatExtra("wave_detection_hold_s", 2.0f);
        int blinkHistorySize = intExtra("blink_history_size", 120);
        int blinkMinHistory = intExtra("blink_min_history", 20);
        float blinkThresholdK = floatExtra("blink_threshold_k", 2.5f, "blink_threshold_k", "blink-threshold-k");
        float blinkMinScore = floatExtra("blink_min_score", 0.006f, "blink_min_score", "blink-min-score");
        float blinkRefractoryS = floatExtra("blink_refractory_s", 1.05f, "blink_refractory", "blink-refractory");
        float blinkBaselineFreezeS = floatExtra("blink_baseline_freeze_s", 0.60f);
        int blinkShortWindow = intExtra("blink_short_window", 9);
        String twinkleCandidateWindows = stringExtra("twinkle_candidate_windows", "", "blink_candidate_windows", "blink-candidate-windows");
        int twinkleMinCandidateVotes = intExtra("twinkle_min_candidate_votes", 1, "blink_min_candidate_votes", "blink-min-candidate-votes");
        int blinkPhasePairLag = intExtra("blink_phase_pair_lag", 3);
        float blinkAbsoluteScoreFloor = floatExtra("blink_absolute_score_floor", 0.0f, "blink_absolute_score_floor", "blink-absolute-score-floor");
        float blinkPhaseStepFloor = floatExtra("blink_phase_step_floor", 0.015f, "blink_phase_step_floor", "blink-phase-step-floor");
        float blinkStartupIgnoreS = floatExtra("blink_startup_ignore_s", 0.0f, "blink_startup_ignore", "blink-startup-ignore");
        float blinkReleaseRatio = floatExtra("blink_release_ratio", 0.4f, "blink_release_ratio", "blink-release-ratio");
        boolean twinklePeakGateEnabled = booleanExtra("twinkle_peak_gate_enabled", true, true, "blink_disable_twinkle_peak_gate", "blink-disable-twinkle-peak-gate");
        float twinklePeakMinRatio = floatExtra("twinkle_peak_min_ratio", 1.0f, "blink_twinkle_peak_min_ratio", "blink-twinkle-peak-min-ratio");
        float twinkleMaxPeakScore = floatExtra("twinkle_max_peak_score", 1.2f, "blink_twinkle_max_peak_score", "blink-twinkle-max-peak-score");
        float twinkleMaxMotionEnergy = floatExtra("twinkle_max_motion_energy", 0.22f, "blink_twinkle_max_motion_energy", "blink-twinkle-max-motion-energy");
        int twinkleMaxSignChanges = intExtra("twinkle_max_sign_changes", 2, "blink_twinkle_max_sign_changes", "blink-twinkle-max-sign-changes");
        float twinkleLargeMotionScore = floatExtra("twinkle_large_motion_score", 1.5f, "blink_twinkle_large_motion_score", "blink-twinkle-large-motion-score");
        float twinkleLargeMotionEnergy = floatExtra("twinkle_large_motion_energy", 0.18f, "blink_twinkle_large_motion_energy", "blink-twinkle-large-motion-energy");
        float twinkleLargeMotionSuppressS = floatExtra("twinkle_large_motion_suppress_s", 0.75f, "blink_twinkle_large_motion_suppress", "blink-twinkle-large-motion-suppress");
        float twinkleFmcwMinAmplitude = floatExtra("twinkle_fmcw_min_amplitude", 0.005f, "blink_twinkle_fmcw_min_amplitude", "blink-twinkle-fmcw-min-amplitude");
        float twinkleFmcwMinScore = floatExtra("twinkle_fmcw_min_score", 0.09f, "blink_twinkle_fmcw_min_score", "blink-twinkle-fmcw-min-score");
        float twinkleFmcwPhasePairWeight = floatExtra("twinkle_fmcw_phase_pair_weight", 0.5f, "blink_twinkle_fmcw_phase_pair_weight", "blink-twinkle-fmcw-phase-pair-weight");
        float twinkleFmcwMaxAmplitudeDeltaRatio = floatExtra("twinkle_fmcw_max_amplitude_delta_ratio", 0.45f, "blink_twinkle_fmcw_max_amplitude_delta_ratio", "blink-twinkle-fmcw-max-amplitude-delta-ratio");
        float twinkleFmcwMinRangeSpreadRatio = floatExtra("twinkle_fmcw_min_range_spread_ratio", 0.0f, "blink_twinkle_fmcw_min_range_spread_ratio", "blink-twinkle-fmcw-min-range-spread-ratio");
        float twinkleFmcwRefractoryS = floatExtra("twinkle_fmcw_refractory_s", 1.3f, "blink_twinkle_fmcw_refractory", "blink-twinkle-fmcw-refractory");
        boolean twinkleFmcwUseIntraChirpPhasePair = booleanExtra("twinkle_fmcw_use_intra_chirp_phase_pair", false, "blink_twinkle_fmcw_use_intra_chirp_phase_pair", "blink-twinkle-fmcw-use-intra-chirp-phase-pair");
        boolean twinkleFmcwUseOrthogonality = booleanExtra("twinkle_fmcw_use_orthogonality", false, "blink_twinkle_fmcw_use_orthogonality", "blink-twinkle-fmcw-use-orthogonality");
        int shapeSmoothingWindow = intExtra("shape_smoothing_window", 5, "shape_smoothing_window", "shape-smoothing-window");
        int shapeDetectionWindow = intExtra("shape_detection_window", 30, "shape_detection_window", "shape-detection-window");
        float shapeMinEdgeLenS = floatExtra("shape_min_edge_len_s", 0.05f, "shape_min_edge_len_s", "shape-min-edge-len-s");
        float shapeMaxEdgeLenS = floatExtra("shape_max_edge_len_s", 0.5f, "shape_max_edge_len_s", "shape-max-edge-len-s");
        float shapeEdgeSigmaK = floatExtra("shape_edge_sigma_k", 3.0f, "shape_edge_sigma_k", "shape-edge-sigma-k");
        float shapeRefractoryS = floatExtra("shape_refractory_s", 0.5f, "shape_refractory_s", "shape-refractory-s");
        String neuralModelPath = stringExtra("neural_model_path", "", "neural_model_path", "neural-model-path");
        boolean noCamera = booleanExtra("no_camera", false, "no_camera", "no-camera");
        boolean noVisualLabels = booleanExtra("no_visual_labels", false, "no_visual_labels", "no-visual-labels");
        androidVisualLabelsEnabled = shouldRecordVisualLabels(noVisualLabels);
        boolean autoStart = booleanExtra("auto_start", false, "auto_start", "auto-start");
        boolean androidStageDiagnostics = booleanExtra("android_stage_diagnostics", false, "android_stage_diagnostics", "android-stage-diagnostics");
        Python py = Python.getInstance();
        PyObject bridge = py.getModule("android_bridge");
        File sessionRoot = resolveSessionRoot();
        try {
            engine = bridge.callAttr(
                    "create_engine",
                    new Kwarg("mode", mode),
                    new Kwarg("blink_method", blinkMethod),
                    new Kwarg("signal_mode", signalMode),
                    new Kwarg("sample_rate", sampleRate),
                    new Kwarg("chunk_size", chunkSize),
                    new Kwarg("tone_hz", toneHz),
                    new Kwarg("amplitude", amplitude),
                    new Kwarg("input_device", inputDevice),
                    new Kwarg("output_device", outputDevice),
                    new Kwarg("camera_index", cameraIndex),
                    new Kwarg("camera_backend", cameraBackend),
                    new Kwarg("camera_width", cameraWidth),
                    new Kwarg("camera_height", cameraHeight),
                    new Kwarg("camera_fps", cameraFps),
                    new Kwarg("list_cameras", listCameras),
                    new Kwarg("camera_probe_count", cameraProbeCount),
                    new Kwarg("visual_ear_threshold", visualEarThreshold),
                    new Kwarg("visual_consecutive_frames", visualConsecutiveFrames),
                    new Kwarg("visual_min_detection_confidence", visualMinDetectionConfidence),
                    new Kwarg("visual_min_tracking_confidence", visualMinTrackingConfidence),
                    new Kwarg("fmcw_freq_low", fmcwFreqLow),
                    new Kwarg("fmcw_freq_high", fmcwFreqHigh),
                    new Kwarg("fmcw_chirp_duration", fmcwChirpDuration),
                    new Kwarg("fmcw_lowpass_cutoff", fmcwLowpassCutoff),
                    new Kwarg("fmcw_range_bin", fmcwRangeBin),
                    new Kwarg("fmcw_motion_amplitude_floor", fmcwMotionAmplitudeFloor),
                    new Kwarg("fmcw_emission", fmcwEmission),
                    new Kwarg("uao_pulse_freq_low", uaoPulseFreqLow),
                    new Kwarg("uao_pulse_freq_high", uaoPulseFreqHigh),
                    new Kwarg("uao_pulse_chirp_samples", uaoPulseChirpSamples),
                    new Kwarg("uao_pulse_interval_samples", uaoPulseIntervalSamples),
                    new Kwarg("uao_pulse_analysis_samples", uaoPulseAnalysisSamples),
                    new Kwarg("wave_history_size", waveHistorySize),
                    new Kwarg("wave_min_history", waveMinHistory),
                    new Kwarg("wave_threshold_k", waveThresholdK),
                    new Kwarg("wave_min_energy", waveMinEnergy),
                    new Kwarg("wave_refractory_s", waveRefractoryS),
                    new Kwarg("wave_baseline_freeze_s", waveBaselineFreezeS),
                    new Kwarg("wave_detection_hold_s", waveDetectionHoldS),
                    new Kwarg("blink_history_size", blinkHistorySize),
                    new Kwarg("blink_min_history", blinkMinHistory),
                    new Kwarg("blink_threshold_k", blinkThresholdK),
                    new Kwarg("blink_min_score", blinkMinScore),
                    new Kwarg("blink_refractory_s", blinkRefractoryS),
                    new Kwarg("blink_baseline_freeze_s", blinkBaselineFreezeS),
                    new Kwarg("blink_short_window", blinkShortWindow),
                    new Kwarg("twinkle_candidate_windows", twinkleCandidateWindows),
                    new Kwarg("twinkle_min_candidate_votes", twinkleMinCandidateVotes),
                    new Kwarg("blink_phase_pair_lag", blinkPhasePairLag),
                    new Kwarg("blink_absolute_score_floor", blinkAbsoluteScoreFloor),
                    new Kwarg("blink_phase_step_floor", blinkPhaseStepFloor),
                    new Kwarg("blink_startup_ignore_s", blinkStartupIgnoreS),
                    new Kwarg("blink_release_ratio", blinkReleaseRatio),
                    new Kwarg("twinkle_peak_gate_enabled", twinklePeakGateEnabled),
                    new Kwarg("twinkle_peak_min_ratio", twinklePeakMinRatio),
                    new Kwarg("twinkle_max_peak_score", twinkleMaxPeakScore),
                    new Kwarg("twinkle_max_motion_energy", twinkleMaxMotionEnergy),
                    new Kwarg("twinkle_max_sign_changes", twinkleMaxSignChanges),
                    new Kwarg("twinkle_large_motion_score", twinkleLargeMotionScore),
                    new Kwarg("twinkle_large_motion_energy", twinkleLargeMotionEnergy),
                    new Kwarg("twinkle_large_motion_suppress_s", twinkleLargeMotionSuppressS),
                    new Kwarg("twinkle_fmcw_min_amplitude", twinkleFmcwMinAmplitude),
                    new Kwarg("twinkle_fmcw_min_score", twinkleFmcwMinScore),
                    new Kwarg("twinkle_fmcw_phase_pair_weight", twinkleFmcwPhasePairWeight),
                    new Kwarg("twinkle_fmcw_max_amplitude_delta_ratio", twinkleFmcwMaxAmplitudeDeltaRatio),
                    new Kwarg("twinkle_fmcw_min_range_spread_ratio", twinkleFmcwMinRangeSpreadRatio),
                    new Kwarg("twinkle_fmcw_refractory_s", twinkleFmcwRefractoryS),
                    new Kwarg("twinkle_fmcw_use_intra_chirp_phase_pair", twinkleFmcwUseIntraChirpPhasePair),
                    new Kwarg("twinkle_fmcw_use_orthogonality", twinkleFmcwUseOrthogonality),
                    new Kwarg("shape_smoothing_window", shapeSmoothingWindow),
                    new Kwarg("shape_detection_window", shapeDetectionWindow),
                    new Kwarg("shape_min_edge_len_s", shapeMinEdgeLenS),
                    new Kwarg("shape_max_edge_len_s", shapeMaxEdgeLenS),
                    new Kwarg("shape_edge_sigma_k", shapeEdgeSigmaK),
                    new Kwarg("shape_refractory_s", shapeRefractoryS),
                    new Kwarg("neural_model_path", neuralModelPath),
                    new Kwarg("no_camera", noCamera),
                    new Kwarg("no_visual_labels", noVisualLabels),
                    new Kwarg("session_root", sessionRoot.getAbsolutePath()),
                    new Kwarg("max_duration_s", maxDurationS < 0.0f ? null : maxDurationS),
                    new Kwarg("auto_start_session", false),
                    new Kwarg("android_stage_diagnostics", androidStageDiagnostics));
        } catch (Exception ex) {
            handleInitializePythonFailure(ex);
            return;
        }
        toggleButton.setEnabled(true);
        setMarkerButtonsEnabled(false);
        setStatus("Ready", "Core Python algorithm files are synced from twinkle.");
        Log.i(TAG, "initializePython ready mode=" + detectorMode + " signalMode=" + signalMode + " chunkSize=" + chunkSize);
        if (listCameras) {
            toggleButton.setEnabled(false);
            toggleButton.setText("Start");
            setMarkerButtonsEnabled(false);
            keepScreenOn(false);
            listAndroidCameras();
            return;
        }
        if (autoStart) {
            startDetection();
        }
    }

    private void handleInitializePythonFailure(Exception ex) {
        Log.i(TAG, "initializePython failed: " + ex.getMessage());
        engine = null;
        pythonSessionActive = false;
        running.set(false);
        toggleButton.setEnabled(false);
        toggleButton.setText("Start");
        setMarkerButtonsEnabled(false);
        keepScreenOn(false);
        setStatus("Python initialization failed", ex.getMessage());
    }

    private int resolveChunkSize(String signalMode, int sampleRate, float fmcwChirpDuration, int uaoPulseIntervalSamples) {
        if ("fmcw".equals(signalMode)) {
            return Math.round(sampleRate * fmcwChirpDuration);
        }
        if ("uao_pulse".equals(signalMode)) {
            return uaoPulseIntervalSamples;
        }
        return intExtra("chunk_size", DEFAULT_CHUNK_SIZE, "chunk_size", "chunk-size");
    }

    private File resolveSessionRoot() {
        String requestedSessionRoot = stringExtra("session_root", "", "session_root", "session-root");
        if (!requestedSessionRoot.isEmpty()) {
            return new File(requestedSessionRoot);
        }
        File externalFilesDir = getExternalFilesDir(null);
        if (externalFilesDir != null) {
            return new File(externalFilesDir, "sessions");
        }
        return new File(getFilesDir(), "sessions");
    }

    private void listAndroidCameras() {
        ListenableFuture<ProcessCameraProvider> cameraProviderFuture = ProcessCameraProvider.getInstance(this);
        cameraProviderFuture.addListener(() -> {
            StringBuilder cameraList = new StringBuilder();
            try {
                if (!lifecycleRegistry.getCurrentState().isAtLeast(Lifecycle.State.STARTED)) {
                    return;
                }
                ProcessCameraProvider cameraProvider = cameraProviderFuture.get();
                int count = 0;
                for (androidx.camera.core.CameraInfo cameraInfo : cameraProvider.getAvailableCameraInfos()) {
                    if (count >= Math.max(0, cameraProbeCount)) {
                        break;
                    }
                    String cameraId = Camera2CameraInfo.from(cameraInfo).getCameraId();
                    if (cameraList.length() > 0) {
                        cameraList.append("\n");
                    }
                    cameraList.append("[").append(cameraId).append("] ok");
                    count += 1;
                }
                if (cameraList.length() == 0) {
                    cameraList.append("no cameras");
                }
                Log.i(TAG, "camera probe " + cameraList);
                runOnUiThread(() -> setStatus("Cameras", cameraList.toString()));
            } catch (Exception ex) {
                Log.i(TAG, "camera probe unavailable: " + ex.getMessage());
                runOnUiThread(() -> setStatus("Cameras unavailable", ex.getMessage()));
            }
        }, ContextCompat.getMainExecutor(this));
    }

    private void onToggleClicked(View ignored) {
        if (running.get()) {
            stopDetection();
        } else {
            startDetection();
        }
    }

    private void startDetection() {
        Log.i(TAG, "startDetection");
        if (engine == null || running.getAndSet(true)) {
            return;
        }
        try {
            currentSessionDir = engine.callAttr("start_session_dir").toString();
            pythonSessionActive = true;
            Log.i(TAG, "session started " + currentSessionDir);
            resetAndroidCameraSessionState();
            sessionStartedAtNs = System.nanoTime();
            if (cameraRequestedByIntent) {
                startCameraRecording(new File(currentSessionDir, "camera.mp4"));
            }
        } catch (Exception ex) {
            running.set(false);
            closePythonSession("session_start_error:" + ex.getMessage());
            toggleButton.setText("Start");
            setMarkerButtonsEnabled(false);
            keepScreenOn(false);
            setStatus("Session not started", ex.getMessage());
            return;
        }
        acousticVisualizationView.clear();
        setMarkerButtonsEnabled(true);
        keepScreenOn(true);
        setStatus("Recording", currentSessionDir);
        toggleButton.setText("Stop");
        audioLoopShutdownReason = "audio_loop_stopped";
        audioThread = new Thread(this::runAudioLoop, "twinkle-audio-loop");
        audioThread.start();
    }

    private void stopDetection() {
        stopDetection("user_stop");
    }

    private void stopDetection(String shutdownReason) {
        audioLoopShutdownReason = shutdownReason;
        running.set(false);
        stopCameraRecording();
        if (audioThread != null) {
            try {
                audioThread.join(1000);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
            audioThread = null;
        }
        closePythonSession(audioLoopShutdownReason);
        runOnUiThread(() -> {
            toggleButton.setText("Start");
            setMarkerButtonsEnabled(false);
            keepScreenOn(false);
            setStatus("Stopped", currentSessionDir);
        });
    }

    private void resetAndroidCameraSessionState() {
        activeCameraOutputFile = null;
        activeCameraSessionDir = "";
        activeCameraStopRequested = false;
        pendingCameraVideoSaved = null;
        pendingCameraRuntimeError = null;
        androidFrameAnalysisBound = false;
        selectedCameraId = "";
        sessionStartedAtNs = -1L;
    }

    private synchronized void closePythonSession(String reason) {
        Log.i(TAG, "closePythonSession reason=" + reason + " active=" + pythonSessionActive);
        if (engine == null || !pythonSessionActive) {
            return;
        }
        pythonSessionActive = false;
        try {
            engine.callAttr("stop_session", reason);
        } catch (Exception ignored) {
        }
        if (pendingCameraVideoSaved != null) {
            writeAndroidCameraMetadata(pendingCameraVideoSaved, pendingCameraRuntimeError);
        } else if (pendingCameraRuntimeError != null) {
            writeAndroidCameraMetadata(false, pendingCameraRuntimeError);
        }
    }

    private void writeManualMarker(String label, String key) {
        if (engine == null) {
            return;
        }
        try {
            PyObject marker = engine.callAttr("write_marker", new Kwarg("label", label), new Kwarg("key", key));
            double timeS = marker.get("time_s").toDouble();
            runOnUiThread(() -> setStatus("Marker saved", String.format(Locale.US, "%s at %.2fs", label, timeS)));
        } catch (Exception ex) {
            runOnUiThread(() -> setStatus("Marker not saved", ex.getMessage()));
        }
    }

    private boolean recordAndroidVisualEar(double timeS, boolean facePresent, double leftEar, double rightEar) {
        if (engine == null) {
            return false;
        }
        try {
            PyObject state = engine.callAttr(
                    "record_android_visual_ear",
                    new Kwarg("time_s", timeS),
                    new Kwarg("face_present", facePresent),
                    new Kwarg("left_ear", leftEar),
                    new Kwarg("right_ear", rightEar));
            boolean visualBlink = optionalBooleanValue(state, "is_blink_event", false);
            double meanEar = optionalDoubleValue(state, "mean_ear", 0.0);
            int visualBlinkCount = optionalIntValue(state, "blink_count", 0);
            this.visualBlinkCount = visualBlinkCount;
            boolean visualFacePresent = optionalBooleanValue(state, "face_present", facePresent);
            boolean visualClosed = optionalBooleanValue(state, "is_closed", false);
            runOnUiThread(() -> {
                faceOverlayView.setEyesClosed(visualClosed);
                if (visualBlink) {
                    showVisualBlinkFeedback();
                }
                updateVisualStatus(visualFacePresent, meanEar, visualBlinkCount);
            });
            if (visualBlink) {
                runOnUiThread(() -> acousticVisualizationView.addVisualBlink(timeS));
            }
            return true;
        } catch (Exception ex) {
            Log.i(TAG, "android visual EAR label not saved: " + ex.getMessage());
            return false;
        }
    }

    private boolean recordAndroidVisualLandmarks(double timeS, boolean facePresent, double[] flatLandmarkXy) {
        if (engine == null) {
            return false;
        }
        try {
            PyObject state = engine.callAttr(
                    "record_android_visual_landmarks",
                    new Kwarg("time_s", timeS),
                    new Kwarg("face_present", facePresent),
                    new Kwarg("flat_landmark_xy", flatLandmarkXy));
            boolean visualBlink = optionalBooleanValue(state, "is_blink_event", false);
            double meanEar = optionalDoubleValue(state, "mean_ear", 0.0);
            visualBlinkCount = optionalIntValue(state, "blink_count", 0);
            boolean visualFacePresent = optionalBooleanValue(state, "face_present", facePresent);
            boolean visualClosed = optionalBooleanValue(state, "is_closed", false);
            runOnUiThread(() -> {
                faceOverlayView.setEyesClosed(visualClosed);
                if (visualBlink) {
                    showVisualBlinkFeedback();
                }
                updateVisualStatus(visualFacePresent, meanEar, visualBlinkCount);
            });
            if (visualBlink) {
                runOnUiThread(() -> acousticVisualizationView.addVisualBlink(timeS));
            }
            return true;
        } catch (Exception ex) {
            Log.i(TAG, "android visual landmark label not saved: " + ex.getMessage());
            return false;
        }
    }

    private void enableAndroidVisualRuntime() {
        if (engine == null) {
            return;
        }
        try {
            engine.callAttr("enable_android_visual_runtime");
        } catch (Exception ex) {
            Log.i(TAG, "android visual runtime not enabled: " + ex.getMessage());
        }
    }

    private void setMarkerButtonsEnabled(boolean enabled) {
        blinkMarkerButton.setEnabled(enabled);
        largeMotionMarkerButton.setEnabled(enabled);
        markerButton.setEnabled(enabled);
    }

    private void runAudioLoop() {
        Log.i(TAG, "runAudioLoop start sampleRate=" + sampleRate + " chunkSize=" + chunkSize);
        int minRecord = AudioRecord.getMinBufferSize(
                sampleRate,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT);
        int minTrack = AudioTrack.getMinBufferSize(
                sampleRate,
                AudioFormat.CHANNEL_OUT_MONO,
                AudioFormat.ENCODING_PCM_16BIT);
        int recordBuffer = resolveAudioBufferSize(minRecord, chunkSize * 4);
        int trackBuffer = resolveAudioBufferSize(minTrack, chunkSize * 4);

        AudioRecord recorder = null;
        AudioTrack player = null;
        byte[] rxPcm16 = new byte[chunkSize * 2];
        silentInputChunks = 0;
        try {
            recorder = createAudioRecord(recordBuffer);
            player = createAudioTrack(trackBuffer);
            recorder.startRecording();
            player.play();
            long recordingStartedAtMs = System.currentTimeMillis();
            boolean loggedFirstChunk = false;
            while (running.get()) {
                byte[] txPcm16 = engine.callAttr("next_tx_pcm16", chunkSize).toJava(byte[].class);
                writeAllAudioTrackPcm16(player, txPcm16);

                int readBytes = readFullAudioRecordPcm16(recorder, rxPcm16);
                if (readBytes <= 0) {
                    continue;
                }
                if (isSilentPcm16(rxPcm16, readBytes)) {
                    silentInputChunks++;
                    if (silentInputChunks >= SILENT_INPUT_FALLBACK_CHUNKS
                            && activeAudioInputSource.equals("UNPROCESSED")) {
                        Log.i(TAG, "AudioRecord UNPROCESSED returned silence; falling back to MIC");
                        recorder = recreateAudioRecordWithMic(recorder, recordBuffer);
                        silentInputChunks = 0;
                        continue;
                    }
                } else {
                    silentInputChunks = 0;
                }
                PyObject result = engine.callAttr("process_rx_pcm16_summary_with_cached_tx", rxPcm16, readBytes, chunkSize);
                publishResult(result);
                if (!loggedFirstChunk) {
                    loggedFirstChunk = true;
                    Log.i(TAG, "first audio chunk processed readBytes=" + readBytes);
                }
                if (maxDurationS >= 0.0f
                        && System.currentTimeMillis() - recordingStartedAtMs >= Math.round(maxDurationS * 1000.0f)) {
                    audioLoopShutdownReason = "duration_elapsed";
                    Log.i(TAG, "duration elapsed");
                    running.set(false);
                }
            }
        } catch (Exception ex) {
            audioLoopShutdownReason = "audio_loop_error: " + ex.getMessage();
            runOnUiThread(() -> setStatus("Audio loop stopped", ex.getMessage()));
        } finally {
            closePythonSession(audioLoopShutdownReason);
            writeAndroidAudioMetadata(recorder, player, recordBuffer, trackBuffer);
            stopCameraRecording();
            if (recorder != null) {
                try {
                    recorder.stop();
                } catch (Exception ignored) {
                }
                recorder.release();
            }
            if (player != null) {
                try {
                    player.stop();
                } catch (Exception ignored) {
                }
                player.release();
            }
            running.set(false);
            runOnUiThread(() -> {
                toggleButton.setText("Start");
                setMarkerButtonsEnabled(false);
                keepScreenOn(false);
            });
        }
    }

    private void startCameraRecording(File outputFile) {
        if (!androidCameraRuntimeEnabled || activeCameraRecording != null) {
            return;
        }
        String cameraSessionDir = currentSessionDir;
        activeCameraOutputFile = outputFile;
        activeCameraSessionDir = cameraSessionDir;
        activeCameraStopRequested = false;
        pendingCameraVideoSaved = null;
        pendingCameraRuntimeError = null;
        ListenableFuture<ProcessCameraProvider> cameraProviderFuture = ProcessCameraProvider.getInstance(this);
        cameraProviderFuture.addListener(() -> {
            try {
                if (!running.get() || !pythonSessionActive) {
                    closeAndroidVisualRuntime();
                    return;
                }
                if (!isCurrentCameraRecordingSession(cameraSessionDir, outputFile)) {
                    closeAndroidVisualRuntime();
                    return;
                }
                ProcessCameraProvider cameraProvider = cameraProviderFuture.get();
                closeAndroidVisualRuntime();
                Recorder recorder = new Recorder.Builder()
                        .setQualitySelector(QualitySelector.from(androidCameraQuality()))
                        .build();
                videoCapture = new VideoCapture.Builder<>(recorder)
                        .setTargetFrameRate(androidCameraFrameRate())
                        .build();
                Preview preview = new Preview.Builder().build();
                preview.setSurfaceProvider(cameraPreviewView.getSurfaceProvider());
                faceMeshFramesAnalyzed = 0;
                visualLabelsRecorded = 0;
                androidFrameAnalysisBound = false;
                imageAnalysis = null;
                faceLandmarker = null;
                if (androidVisualLabelsEnabled) {
                    imageAnalysis = new ImageAnalysis.Builder()
                            .setTargetResolution(new android.util.Size(640, 480))
                            .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
                            .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                            .build();
                    BaseOptions baseOptions = BaseOptions.builder()
                            .setModelAssetPath("face_landmarker.task")
                            .setDelegate(Delegate.CPU)
                            .build();
                    FaceLandmarker.FaceLandmarkerOptions options = FaceLandmarker.FaceLandmarkerOptions.builder()
                            .setBaseOptions(baseOptions)
                            .setMinFaceDetectionConfidence(0.5f)
                            .setMinTrackingConfidence(0.5f)
                            .setMinFacePresenceConfidence(0.5f)
                            .setNumFaces(1)
                            .setRunningMode(RunningMode.LIVE_STREAM)
                            .setResultListener(this::handleFaceLandmarkerResult)
                            .setErrorListener(error -> Log.i(TAG, "face landmarker unavailable: " + error.getMessage()))
                            .build();
                    faceLandmarker = FaceLandmarker.createFromOptions(this, options);
                    imageAnalysis.setAnalyzer(cameraAnalysisExecutor, this::analyzeCameraFrame);
                }
                cameraProvider.unbindAll();
                CameraSelector selector = androidCameraSelector(cameraProvider);
                if (imageAnalysis != null) {
                    cameraProvider.bindToLifecycle(this, selector, preview, videoCapture, imageAnalysis);
                    androidFrameAnalysisBound = true;
                    enableAndroidVisualRuntime();
                } else {
                    cameraProvider.bindToLifecycle(this, selector, videoCapture);
                }
                FileOutputOptions outputOptions = new FileOutputOptions.Builder(outputFile).build();
                activeCameraRecording = videoCapture.getOutput()
                        .prepareRecording(this, outputOptions)
                        .start(ContextCompat.getMainExecutor(this), this::handleVideoRecordEvent);
                Log.i(TAG, "camera recording started " + outputFile.getAbsolutePath());
            } catch (Exception ex) {
                closeAndroidVisualRuntime();
                pendingCameraVideoSaved = false;
                pendingCameraRuntimeError = "camera_start_error:" + ex.getMessage();
                writeAndroidCameraMetadata(false, pendingCameraRuntimeError);
                Log.i(TAG, "camera recording unavailable: " + ex.getMessage());
            }
        }, ContextCompat.getMainExecutor(this));
    }

    private void analyzeCameraFrame(ImageProxy image) {
        image.getImageInfo().getTimestamp();
        int rotationDegrees = image.getImageInfo().getRotationDegrees();
        if (faceLandmarker == null || !faceMeshInFlight.compareAndSet(false, true)) {
            image.close();
            return;
        }
        visualFrameRotationDegrees = rotationDegrees;
        double timeS = visualFrameTimeS();
        faceMeshFramesAnalyzed++;
        try {
            Bitmap bitmap = image.toBitmap();
            MPImage mpImage = new BitmapImageBuilder(bitmap).build();
            long frameTimeMs = Math.max(0L, Math.round(timeS * 1000.0));
            faceLandmarker.detectAsync(mpImage, frameTimeMs);
        } catch (Exception ex) {
            Log.i(TAG, "face landmarker frame unavailable: " + ex.getMessage());
            faceMeshInFlight.set(false);
        } finally {
            image.close();
        }
    }

    private boolean shouldRecordVisualLabels(boolean noVisualLabels) {
        return "blink".equals(detectorMode) && cameraRequestedByIntent && !noVisualLabels;
    }

    private double visualFrameTimeS() {
        if (sessionStartedAtNs < 0L) {
            return 0.0;
        }
        return (System.nanoTime() - sessionStartedAtNs) / 1_000_000_000.0;
    }

    private void handleFaceLandmarkerResult(FaceLandmarkerResult result, MPImage ignoredImage) {
        double timeS = visualFrameTimeS();
        if (result == null || result.faceLandmarks().isEmpty()) {
            runOnUiThread(() -> {
                faceOverlayView.clearFace();
                visualBlinkCount = 0;
                updateVisualStatus(false, 0.0, 0);
            });
            if (recordAndroidVisualEar(timeS, false, 0.0, 0.0)) {
                visualLabelsRecorded++;
            }
            faceMeshInFlight.set(false);
            return;
        }
        List<NormalizedLandmark> points = result.faceLandmarks().get(0);
        if (points == null || points.size() < 468) {
            faceMeshInFlight.set(false);
            return;
        }
        runOnUiThread(() -> {
            faceOverlayView.setFaceLandmarks(
                    points,
                    ignoredImage.getHeight(),
                    ignoredImage.getWidth(),
                    true,
                    visualFrameRotationDegrees);
            updateVisualStatus(true, Double.NaN, visualBlinkCount);
        });
        double[] flatLandmarkXy = new double[points.size() * 2];
        for (int index = 0; index < points.size(); index++) {
            NormalizedLandmark landmark = points.get(index);
            flatLandmarkXy[index * 2] = landmark.x();
            flatLandmarkXy[index * 2 + 1] = landmark.y();
        }
        if (recordAndroidVisualLandmarks(timeS, true, flatLandmarkXy)) {
            visualLabelsRecorded++;
        }
        faceMeshInFlight.set(false);
    }

    private void updateVisualStatus(boolean facePresent, double meanEar, int blinkCount) {
        if (System.currentTimeMillis() - lastVisualBlinkFeedbackMs < 700L) {
            visualStatusView.setText("视觉眨眼 Visual blink");
            visualStatusView.setTextColor(Color.rgb(255, 64, 160));
            return;
        }
        if (visualFeedbackView != null && System.currentTimeMillis() - lastVisualBlinkFeedbackMs >= 700L) {
            visualFeedbackView.setText(String.format(Locale.US, "视觉状态 Visual: %d", blinkCount));
            visualFeedbackView.setTextColor(Color.rgb(120, 128, 138));
        }
        if (!facePresent) {
            visualStatusView.setText("FACE NOT FOUND");
            visualStatusView.setTextColor(Color.rgb(255, 212, 96));
            return;
        }
        if (!Double.isFinite(meanEar)) {
            visualStatusView.setText(String.format(Locale.US, "FACE FOUND  visual %d", blinkCount));
            visualStatusView.setTextColor(Color.rgb(0, 255, 136));
            return;
        }
        boolean closed = meanEar < 0.22;
        visualStatusView.setText(String.format(
                Locale.US,
                "%s  EAR %.3f  visual %d",
                closed ? "EYES CLOSED" : "EYES OPEN",
                meanEar,
                blinkCount));
        visualStatusView.setTextColor(closed ? Color.rgb(255, 68, 68) : Color.rgb(0, 255, 136));
    }

    private void showVisualBlinkFeedback() {
        lastVisualBlinkFeedbackMs = System.currentTimeMillis();
        visualFeedbackView.setText("视觉眨眼 Visual blink");
        visualFeedbackView.setTextColor(Color.rgb(255, 64, 160));
        visualStatusView.setText("视觉眨眼 Visual blink");
        visualStatusView.setTextColor(Color.rgb(255, 64, 160));
    }

    private void handleVideoRecordEvent(VideoRecordEvent event) {
        if (event instanceof VideoRecordEvent.Finalize) {
            VideoRecordEvent.Finalize finalized = (VideoRecordEvent.Finalize) event;
            if (!isCurrentCameraRecordingSession()) {
                Log.i(TAG, "ignoring camera finalize for inactive session");
                activeCameraRecording = null;
                activeCameraStopRequested = false;
                closeAndroidVisualRuntime();
                return;
            }
            if (finalized.hasError()) {
                Log.i(TAG, "camera recording finalized with error=" + finalized.getError());
                pendingCameraVideoSaved = false;
                pendingCameraRuntimeError = "camera_finalize_error:" + finalized.getError();
                writeAndroidCameraMetadata(false, "camera_finalize_error:" + finalized.getError());
            } else {
                Log.i(TAG, "camera recording finalized");
                pendingCameraVideoSaved = true;
                pendingCameraRuntimeError = null;
                writeAndroidCameraMetadata(true, null);
            }
            activeCameraRecording = null;
            activeCameraStopRequested = false;
            closeAndroidVisualRuntime();
        }
    }

    private boolean isCurrentCameraRecordingSession() {
        return activeCameraSessionDir != null
                && activeCameraSessionDir.equals(currentSessionDir)
                && isCurrentCameraRecordingSession(activeCameraSessionDir, activeCameraOutputFile);
    }

    private boolean isCurrentCameraRecordingSession(String sessionDir, File outputFile) {
        return currentSessionDir != null
                && !currentSessionDir.isEmpty()
                && sessionDir != null
                && sessionDir.equals(currentSessionDir)
                && outputFile != null
                && activeCameraSessionDir != null
                && activeCameraSessionDir.equals(sessionDir)
                && activeCameraOutputFile != null
                && activeCameraOutputFile.equals(outputFile);
    }

    private void stopCameraRecording() {
        closeAndroidVisualRuntime();
        if (activeCameraRecording == null || activeCameraStopRequested) {
            return;
        }
        try {
            activeCameraStopRequested = true;
            activeCameraRecording.stop();
        } catch (Exception ex) {
            Log.i(TAG, "camera recording stop failed: " + ex.getMessage());
            pendingCameraVideoSaved = false;
            pendingCameraRuntimeError = "camera_stop_error:" + ex.getMessage();
            writeAndroidCameraMetadata(false, "camera_stop_error:" + ex.getMessage());
            activeCameraRecording = null;
            activeCameraStopRequested = false;
            activeCameraSessionDir = "";
        }
    }

    private void closeAndroidVisualRuntime() {
        if (imageAnalysis != null) {
            imageAnalysis.clearAnalyzer();
        }
        if (faceLandmarker != null) {
            faceLandmarker.close();
        }
        faceLandmarker = null;
        imageAnalysis = null;
        faceMeshInFlight.set(false);
    }

    private Quality androidCameraQuality() {
        int longEdge = Math.max(cameraWidth, cameraHeight);
        if (longEdge >= 1920) {
            return Quality.FHD;
        }
        if (longEdge >= 1280) {
            return Quality.HD;
        }
        return Quality.SD;
    }

    private int defaultCameraWidth() {
        return "blink".equals(detectorMode) ? 640 : 1280;
    }

    private int defaultCameraHeight() {
        return "blink".equals(detectorMode) ? 480 : 720;
    }

    private Range<Integer> androidCameraFrameRate() {
        int fps = Math.max(1, Math.round(cameraFps));
        return new Range<>(fps, fps);
    }

    private CameraSelector androidCameraSelector(ProcessCameraProvider cameraProvider) {
        if (!cameraIndexRequested) {
            selectedCameraId = "front";
            return CameraSelector.DEFAULT_FRONT_CAMERA;
        }
        String requestedCameraId = String.valueOf(cameraIndex);
        try {
            for (androidx.camera.core.CameraInfo cameraInfo : cameraProvider.getAvailableCameraInfos()) {
                String cameraId = Camera2CameraInfo.from(cameraInfo).getCameraId();
                if (requestedCameraId.equals(cameraId)) {
                    selectedCameraId = requestedCameraId;
                    return new CameraSelector.Builder()
                            .addCameraFilter(cameraInfos -> {
                                ArrayList<androidx.camera.core.CameraInfo> selected = new ArrayList<>();
                                for (androidx.camera.core.CameraInfo info : cameraInfos) {
                                    if (requestedCameraId.equals(Camera2CameraInfo.from(info).getCameraId())) {
                                        selected.add(info);
                                    }
                                }
                                return selected;
                            })
                            .build();
                }
            }
        } catch (Exception ex) {
            Log.i(TAG, "camera index selection unavailable: " + ex.getMessage());
        }
        selectedCameraId = "";
        return CameraSelector.DEFAULT_FRONT_CAMERA;
    }

    private void writeAndroidCameraMetadata(boolean videoSaved, String error) {
        if (currentSessionDir == null || currentSessionDir.isEmpty() || activeCameraOutputFile == null) {
            return;
        }
        File metadataFile = new File(currentSessionDir, "metadata.json");
        if (!metadataFile.exists()) {
            return;
        }
        try {
            String raw = new String(Files.readAllBytes(metadataFile.toPath()), StandardCharsets.UTF_8);
            JSONObject metadata = new JSONObject(raw);
            metadata.put("camera_enabled", true);
            metadata.put("video_saved", videoSaved);
            JSONObject androidCamera = new JSONObject();
            androidCamera.put("enabled", androidCameraRuntimeEnabled);
            androidCamera.put("backend", "CameraX");
            androidCamera.put("requested_backend", cameraBackend);
            androidCamera.put("video_path", activeCameraOutputFile.getAbsolutePath());
            androidCamera.put("requested_index", cameraIndex);
            androidCamera.put("selected_camera_id", selectedCameraId);
            androidCamera.put("requested_width", cameraWidth);
            androidCamera.put("requested_height", cameraHeight);
            androidCamera.put("requested_fps", cameraFps);
            androidCamera.put("quality", androidCameraQuality().toString());
            androidCamera.put("target_frame_rate", androidCameraFrameRate().toString());
            androidCamera.put("frame_analysis_enabled", androidFrameAnalysisBound);
            androidCamera.put("landmark_provider", androidVisualLabelsEnabled ? "MediaPipeFaceLandmarker" : "none");
            androidCamera.put("visual_labels_source", androidVisualLabelsEnabled ? "record_android_visual_landmarks" : "not_connected");
            androidCamera.put("visual_labels_recorded", visualLabelsRecorded);
            androidCamera.put("face_mesh_frames_analyzed", faceMeshFramesAnalyzed);
            androidCamera.put("video_saved", videoSaved);
            if (error != null) {
                androidCamera.put("error", error);
            }
            metadata.put("android_camera_runtime", androidCamera);
            Files.write(metadataFile.toPath(), metadata.toString(2).getBytes(StandardCharsets.UTF_8));
        } catch (Exception ex) {
            Log.i(TAG, "camera metadata update failed: " + ex.getMessage());
        }
    }

    private void writeAndroidAudioMetadata(AudioRecord recorder, AudioTrack player, int recordBuffer, int trackBuffer) {
        if (currentSessionDir == null || currentSessionDir.isEmpty() || recorder == null || player == null) {
            return;
        }
        File metadataFile = new File(currentSessionDir, "metadata.json");
        if (!metadataFile.exists()) {
            return;
        }
        try {
            String raw = new String(Files.readAllBytes(metadataFile.toPath()), StandardCharsets.UTF_8);
            JSONObject metadata = new JSONObject(raw);
            JSONObject androidAudio = new JSONObject();
            androidAudio.put("input_backend", "AudioRecord");
            androidAudio.put("output_backend", "AudioTrack");
            androidAudio.put("sample_rate", sampleRate);
            androidAudio.put("chunk_size", chunkSize);
            androidAudio.put("input_source", activeAudioInputSource);
            androidAudio.put("requested_input_device_id", requestedInputDeviceId);
            androidAudio.put("requested_output_device_id", requestedOutputDeviceId);
            androidAudio.put("routed_input_device_id", audioDeviceId(recorder.getRoutedDevice()));
            androidAudio.put("routed_output_device_id", audioDeviceId(player.getRoutedDevice()));
            androidAudio.put("record_buffer_size_bytes", recordBuffer);
            androidAudio.put("track_buffer_size_bytes", trackBuffer);
            metadata.put("android_audio_runtime", androidAudio);
            Files.write(metadataFile.toPath(), metadata.toString(2).getBytes(StandardCharsets.UTF_8));
        } catch (Exception ex) {
            Log.i(TAG, "audio metadata update failed: " + ex.getMessage());
        }
    }

    private int audioDeviceId(AudioDeviceInfo deviceInfo) {
        return deviceInfo == null ? -1 : deviceInfo.getId();
    }

    private int readFullAudioRecordPcm16(AudioRecord recorder, byte[] data) {
        int offset = 0;
        while (offset < data.length && running.get()) {
            int read = recorder.read(data, offset, data.length - offset);
            if (read < 0) {
                throw new IllegalStateException("AudioRecord read failed: " + read);
            }
            if (read == 0) {
                continue;
            }
            offset += read;
        }
        return offset;
    }

    private boolean isSilentPcm16(byte[] data, int byteCount) {
        int limit = Math.min(Math.max(byteCount, 0), data.length);
        for (int index = 0; index < limit; index++) {
            if (data[index] != 0) {
                return false;
            }
        }
        return limit > 0;
    }

    private void writeAllAudioTrackPcm16(AudioTrack player, byte[] data) {
        int offset = 0;
        while (offset < data.length) {
            int written = player.write(data, offset, data.length - offset);
            if (written <= 0) {
                throw new IllegalStateException("AudioTrack write failed: " + written);
            }
            offset += written;
        }
    }

    private void keepScreenOn(boolean enabled) {
        if (enabled) {
            getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        } else {
            getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        }
    }

    private int resolveAudioBufferSize(int minBufferSize, int fallbackBytes) {
        if (minBufferSize <= 0) {
            return fallbackBytes;
        }
        return Math.max(minBufferSize, fallbackBytes);
    }

    private AudioRecord recreateAudioRecordWithMic(AudioRecord currentRecorder, int bufferSizeBytes) {
        try {
            currentRecorder.stop();
        } catch (Exception ignored) {
        }
        currentRecorder.release();
        AudioRecord recorder = createAudioRecordForSource(MediaRecorder.AudioSource.MIC, "MIC", bufferSizeBytes);
        if (recorder == null) {
            throw new IllegalStateException("Unable to initialize MIC AudioRecord after silent UNPROCESSED input");
        }
        recorder.startRecording();
        return recorder;
    }

    private AudioRecord createAudioRecord(int bufferSizeBytes) {
        AudioRecord recorder = createAudioRecordForSource(
                MediaRecorder.AudioSource.UNPROCESSED,
                "UNPROCESSED",
                bufferSizeBytes);
        if (recorder != null) {
            return recorder;
        }

        recorder = createAudioRecordForSource(MediaRecorder.AudioSource.MIC, "MIC", bufferSizeBytes);
        if (recorder != null) {
            return recorder;
        }
        throw new IllegalStateException("Unable to initialize AudioRecord");
    }

    private AudioRecord createAudioRecordForSource(int source, String sourceName, int bufferSizeBytes) {
        AudioRecord recorder = new AudioRecord(
                source,
                sampleRate,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                bufferSizeBytes);
        if (recorder.getState() != AudioRecord.STATE_INITIALIZED) {
            recorder.release();
            return null;
        }
        activeAudioInputSource = sourceName;
        applyPreferredInputDevice(recorder);
        Log.i(TAG, "AudioRecord initialized source=" + sourceName + " bufferSizeBytes=" + bufferSizeBytes);
        return recorder;
    }

    private AudioTrack createAudioTrack(int bufferSizeBytes) {
        AudioTrack player = new AudioTrack.Builder()
                .setAudioFormat(new AudioFormat.Builder()
                        .setSampleRate(sampleRate)
                        .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                        .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                        .build())
                .setBufferSizeInBytes(bufferSizeBytes)
                .build();
        if (player.getState() == AudioTrack.STATE_INITIALIZED) {
            applyPreferredOutputDevice(player);
            Log.i(TAG, "AudioTrack initialized bufferSizeBytes=" + bufferSizeBytes);
            return player;
        }
        player.release();
        throw new IllegalStateException("Unable to initialize AudioTrack");
    }

    private void applyPreferredInputDevice(AudioRecord recorder) {
        AudioDeviceInfo preferredInput = findAudioDeviceById(AudioManager.GET_DEVICES_INPUTS, requestedInputDeviceId);
        if (preferredInput == null) {
            return;
        }
        boolean routed = recorder.setPreferredDevice(preferredInput);
        Log.i(TAG, "AudioRecord preferred input device id=" + requestedInputDeviceId + " routed=" + routed);
    }

    private void applyPreferredOutputDevice(AudioTrack player) {
        AudioDeviceInfo preferredOutput = findAudioDeviceById(AudioManager.GET_DEVICES_OUTPUTS, requestedOutputDeviceId);
        if (preferredOutput == null) {
            return;
        }
        boolean routed = player.setPreferredDevice(preferredOutput);
        Log.i(TAG, "AudioTrack preferred output device id=" + requestedOutputDeviceId + " routed=" + routed);
    }

    private AudioDeviceInfo findAudioDeviceById(int flags, int deviceId) {
        if (deviceId < 0) {
            return null;
        }
        AudioManager audioManager = (AudioManager) getSystemService(AUDIO_SERVICE);
        if (audioManager == null) {
            return null;
        }
        for (AudioDeviceInfo device : audioManager.getDevices(flags)) {
            if (device.getId() == deviceId) {
                return device;
            }
        }
        Log.i(TAG, "Requested audio device id not found: " + deviceId);
        return null;
    }

    private void publishResult(PyObject result) {
        boolean isEvent = dictValue(result, "is_event").toBoolean();
        int eventId = dictValue(result, "event_id").toInt();
        double timeS = dictValue(result, "time_s").toDouble();
        double score = dictValue(result, "score").toDouble();
        double fmcwScore = optionalDoubleValue(result, "fmcw_score", 0.0);
        double detectorScore = optionalDoubleValue(result, "detector_score", score);
        String scoreSource = optionalStringValue(result, "score_source", "detector_score");
        double threshold = dictValue(result, "threshold").toDouble();
        double motion = dictValue(result, "motion_energy").toDouble();
        String detectedTitle = "wave".equals(detectorMode) ? "WAVE DETECTED" : "BLINK CANDIDATE";
        String title = isEvent ? detectedTitle : "Listening";
        String detail = String.format(
                Locale.US,
                "score %.4f / threshold %.4f\nfmcw %.4f\nmotion %.4f\ndetector %.4f\nsource %s\nevents %d",
                score,
                threshold,
                fmcwScore,
                motion,
                detectorScore,
                scoreSource,
                eventId);
        runOnUiThread(() -> {
            acousticVisualizationView.addSample(timeS, score, threshold, motion, fmcwScore, isEvent, eventId);
            setStatus(title, detail);
        });
    }

    private static class AcousticBlinkVisualizationView extends View {
        private static final int MAX_SAMPLES = 160;
        private final double[] timeHistory = new double[MAX_SAMPLES];
        private final double[] scoreHistory = new double[MAX_SAMPLES];
        private final double[] fmcwHistory = new double[MAX_SAMPLES];
        private final double[] thresholdHistory = new double[MAX_SAMPLES];
        private final double[] motionHistory = new double[MAX_SAMPLES];
        private final boolean[] eventHistory = new boolean[MAX_SAMPLES];
        private final boolean[] visualBlinkHistory = new boolean[MAX_SAMPLES];
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private int sampleCount = 0;
        private int nextIndex = 0;
        private int latestEventId = 0;

        AcousticBlinkVisualizationView(Context context) {
            super(context);
            setWillNotDraw(false);
        }

        void clear() {
            sampleCount = 0;
            nextIndex = 0;
            latestEventId = 0;
            for (int index = 0; index < MAX_SAMPLES; index++) {
                timeHistory[index] = 0.0;
                scoreHistory[index] = 0.0;
                fmcwHistory[index] = 0.0;
                thresholdHistory[index] = 0.0;
                motionHistory[index] = 0.0;
                eventHistory[index] = false;
                visualBlinkHistory[index] = false;
            }
            invalidate();
        }

        void addSample(double timeS, double score, double threshold, double motion, double fmcwScore, boolean isEvent, int eventId) {
            int index = nextIndex;
            timeHistory[index] = finiteOrZero(timeS);
            scoreHistory[index] = finiteOrZero(score);
            fmcwHistory[index] = finiteOrZero(fmcwScore);
            thresholdHistory[index] = finiteOrZero(threshold);
            motionHistory[index] = finiteOrZero(motion);
            eventHistory[index] = isEvent;
            if (eventId > latestEventId) {
                latestEventId = eventId;
            }
            nextIndex = (nextIndex + 1) % MAX_SAMPLES;
            sampleCount = Math.min(sampleCount + 1, MAX_SAMPLES);
            invalidate();
        }

        void addVisualBlink(double timeS) {
            if (sampleCount <= 0) {
                return;
            }
            int index = nearestSampleIndexForTime(timeS);
            visualBlinkHistory[index] = true;
            invalidate();
        }

        private int nearestSampleIndexForTime(double timeS) {
            double target = finiteOrZero(timeS);
            int bestIndex = historyIndex(0);
            double bestDistance = Math.abs(timeHistory[bestIndex] - target);
            for (int i = 1; i < sampleCount; i++) {
                int index = historyIndex(i);
                double distance = Math.abs(timeHistory[index] - target);
                if (distance < bestDistance) {
                    bestDistance = distance;
                    bestIndex = index;
                }
            }
            return bestIndex;
        }

        @Override
        protected void onDraw(Canvas canvas) {
            super.onDraw(canvas);
            int width = getWidth();
            int height = getHeight();
            if (width <= 0 || height <= 0) {
                return;
            }
            canvas.drawColor(Color.rgb(16, 18, 22));
            float left = 48.0f;
            float top = 18.0f;
            float right = width - 14.0f;
            float bottom = height - 32.0f;
            if (right <= left || bottom <= top) {
                return;
            }

            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(1.0f);
            paint.setColor(Color.rgb(58, 64, 72));
            canvas.drawLine(left, bottom, right, bottom, paint);
            canvas.drawLine(left, top, left, bottom, paint);
            for (int grid = 1; grid < 4; grid++) {
                float y = top + (bottom - top) * grid / 4.0f;
                canvas.drawLine(left, y, right, y, paint);
            }

            paint.setStyle(Paint.Style.FILL);
            paint.setTextSize(24.0f);
            paint.setColor(Color.rgb(229, 234, 242));
            canvas.drawText("Acoustic blink", left, 26.0f, paint);
            paint.setTextSize(18.0f);
            paint.setColor(Color.rgb(156, 164, 174));
            canvas.drawText("events " + latestEventId, left, height - 8.0f, paint);

            if (sampleCount == 0) {
                paint.setTextSize(20.0f);
                paint.setColor(Color.rgb(120, 128, 138));
                canvas.drawText("Waiting for audio frames", left, (top + bottom) / 2.0f, paint);
                return;
            }

            double maxValue = maxVisibleValue();
            drawEvents(canvas, left, top, right, bottom);
            drawVisualBlinks(canvas, left, top, right, bottom);
            drawSeries(canvas, thresholdHistory, sampleCount, left, top, right, bottom, maxValue, Color.rgb(252, 184, 75), 2.0f);
            drawSeries(canvas, motionHistory, sampleCount, left, top, right, bottom, maxValue, Color.rgb(98, 207, 158), 2.0f);
            drawSeries(canvas, scoreHistory, sampleCount, left, top, right, bottom, maxValue, Color.rgb(82, 151, 255), 3.0f);
            drawSeries(canvas, fmcwHistory, sampleCount, left, top, right, bottom, maxValue, Color.rgb(156, 114, 255), 3.5f);

            drawLegend(canvas, right);
        }

        private double maxVisibleValue() {
            double maxValue = 0.001;
            for (int i = 0; i < sampleCount; i++) {
                int index = historyIndex(i);
                maxValue = Math.max(maxValue, Math.abs(scoreHistory[index]));
                maxValue = Math.max(maxValue, Math.abs(fmcwHistory[index]));
                maxValue = Math.max(maxValue, Math.abs(thresholdHistory[index]));
                maxValue = Math.max(maxValue, Math.abs(motionHistory[index]));
            }
            return maxValue * 1.15;
        }

        private void drawEvents(Canvas canvas, float left, float top, float right, float bottom) {
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(2.0f);
            paint.setColor(Color.rgb(255, 96, 96));
            for (int i = 0; i < sampleCount; i++) {
                int index = historyIndex(i);
                if (!eventHistory[index]) {
                    continue;
                }
                float x = xForSample(i, left, right);
                canvas.drawLine(x, top, x, bottom, paint);
            }
        }

        private void drawVisualBlinks(Canvas canvas, float left, float top, float right, float bottom) {
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(4.0f);
            paint.setColor(Color.rgb(255, 64, 160));
            for (int i = 0; i < sampleCount; i++) {
                int index = historyIndex(i);
                if (!visualBlinkHistory[index]) {
                    continue;
                }
                float x = xForSample(i, left, right);
                canvas.drawLine(x, top, x, bottom, paint);
                paint.setStyle(Paint.Style.FILL);
                canvas.drawCircle(x, top + 12.0f, 7.0f, paint);
                paint.setStyle(Paint.Style.STROKE);
            }
        }

        private void drawSeries(
                Canvas canvas,
                double[] values,
                int count,
                float left,
                float top,
                float right,
                float bottom,
                double maxValue,
                int color,
                float strokeWidth) {
            if (count < 2) {
                return;
            }
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(strokeWidth);
            paint.setColor(color);
            float previousX = xForSample(0, left, right);
            float previousY = yForValue(values[historyIndex(0)], top, bottom, maxValue);
            for (int i = 1; i < count; i++) {
                float x = xForSample(i, left, right);
                float y = yForValue(values[historyIndex(i)], top, bottom, maxValue);
                canvas.drawLine(previousX, previousY, x, y, paint);
                previousX = x;
                previousY = y;
            }
        }

        private void drawLegend(Canvas canvas, float right) {
            paint.setStyle(Paint.Style.FILL);
            paint.setTextSize(15.0f);
            float x = Math.max(56.0f, right - 280.0f);
            drawLegendItem(canvas, x, 24.0f, Color.rgb(82, 151, 255), "声学分数 Score");
            drawLegendItem(canvas, x, 42.0f, Color.rgb(156, 114, 255), "FMCW分数 FMCW");
            drawLegendItem(canvas, x, 60.0f, Color.rgb(252, 184, 75), "声学阈值 Threshold");
            drawLegendItem(canvas, x, 78.0f, Color.rgb(98, 207, 158), "运动能量 Motion");
            drawLegendItem(canvas, x, 96.0f, Color.rgb(255, 64, 160), "视觉眨眼 Visual");
        }

        private void drawLegendItem(Canvas canvas, float x, float y, int color, String label) {
            paint.setColor(color);
            canvas.drawCircle(x, y - 5.0f, 5.0f, paint);
            paint.setColor(Color.rgb(210, 216, 224));
            canvas.drawText(label, x + 14.0f, y, paint);
        }

        private int historyIndex(int visibleIndex) {
            int start = (nextIndex - sampleCount + MAX_SAMPLES) % MAX_SAMPLES;
            return (start + visibleIndex) % MAX_SAMPLES;
        }

        private float xForSample(int visibleIndex, float left, float right) {
            if (sampleCount <= 1) {
                return left;
            }
            return left + (right - left) * visibleIndex / (sampleCount - 1.0f);
        }

        private float yForValue(double value, float top, float bottom, double maxValue) {
            double normalized = Math.max(0.0, Math.min(1.0, value / maxValue));
            return (float) (bottom - normalized * (bottom - top));
        }

        private double finiteOrZero(double value) {
            return Double.isFinite(value) ? value : 0.0;
        }
    }

    private static class FaceOverlayView extends View {
        private static final int[] LEFT_EYE_CONTOUR = {
                362, 382, 381, 380, 374, 373, 390, 249,
                263, 466, 388, 387, 386, 385, 384, 398
        };
        private static final int[] RIGHT_EYE_CONTOUR = {
                33, 7, 163, 144, 145, 153, 154, 155,
                133, 173, 157, 158, 159, 160, 161, 246
        };
        private final Paint landmarkPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint eyePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private List<NormalizedLandmark> face;
        private int imageWidth = 1;
        private int imageHeight = 1;
        private boolean frontCamera = true;
        private int rotationDegrees = 0;

        FaceOverlayView(Context context) {
            super(context);
            setWillNotDraw(false);
            landmarkPaint.setColor(Color.rgb(0, 255, 136));
            landmarkPaint.setStyle(Paint.Style.FILL);
            landmarkPaint.setStrokeWidth(3.0f);
            eyePaint.setColor(Color.rgb(0, 255, 136));
            eyePaint.setStyle(Paint.Style.STROKE);
            eyePaint.setStrokeWidth(2.5f);
        }

        void setFaceLandmarks(
                List<NormalizedLandmark> landmarks,
                int imageWidth,
                int imageHeight,
                boolean frontCamera,
                int rotationDegrees) {
            this.face = landmarks;
            this.imageWidth = Math.max(1, imageWidth);
            this.imageHeight = Math.max(1, imageHeight);
            this.frontCamera = frontCamera;
            this.rotationDegrees = rotationDegrees;
            invalidate();
        }

        void clearFace() {
            this.face = null;
            invalidate();
        }

        void setEyesClosed(boolean closed) {
            eyePaint.setColor(closed ? Color.rgb(255, 68, 68) : Color.rgb(0, 255, 136));
            invalidate();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            super.onDraw(canvas);
            if (face == null || face.isEmpty()) {
                return;
            }
            boolean needsSwap = rotationDegrees == 90 || rotationDegrees == 270;
            int imgW = needsSwap ? imageHeight : imageWidth;
            int imgH = needsSwap ? imageWidth : imageHeight;
            float scale = Math.min(getWidth() / (float) imgW, getHeight() / (float) imgH);
            float offsetX = (getWidth() - imgW * scale) / 2.0f;
            float offsetY = (getHeight() - imgH * scale) / 2.0f;

            for (int i = 0; i < face.size(); i += 4) {
                NormalizedLandmark landmark = face.get(i);
                float cx = mapX(landmark.x(), landmark.y(), needsSwap, scale, offsetX, imgW);
                float cy = mapY(landmark.x(), landmark.y(), needsSwap, scale, offsetY, imgH);
                canvas.drawCircle(cx, cy, 2.0f, landmarkPaint);
            }
            drawEyeContour(canvas, face, LEFT_EYE_CONTOUR, needsSwap, scale, offsetX, offsetY, imgW, imgH);
            drawEyeContour(canvas, face, RIGHT_EYE_CONTOUR, needsSwap, scale, offsetX, offsetY, imgW, imgH);
        }

        private float mapX(float nx, float ny, boolean needsSwap, float scale, float offsetX, int imgW) {
            float raw = needsSwap ? ny * imgW : nx * imgW;
            float mapped = raw * scale + offsetX;
            return frontCamera ? getWidth() - mapped : mapped;
        }

        private float mapY(float nx, float ny, boolean needsSwap, float scale, float offsetY, int imgH) {
            float raw = needsSwap ? (1.0f - nx) * imgH : ny * imgH;
            return raw * scale + offsetY;
        }

        private void drawEyeContour(
                Canvas canvas,
                List<NormalizedLandmark> landmarks,
                int[] indices,
                boolean needsSwap,
                float scale,
                float offsetX,
                float offsetY,
                int imgW,
                int imgH) {
            for (int i = 0; i < indices.length; i++) {
                int firstIndex = indices[i];
                int secondIndex = indices[(i + 1) % indices.length];
                if (firstIndex >= landmarks.size() || secondIndex >= landmarks.size()) {
                    continue;
                }
                NormalizedLandmark first = landmarks.get(firstIndex);
                NormalizedLandmark second = landmarks.get(secondIndex);
                canvas.drawLine(
                        mapX(first.x(), first.y(), needsSwap, scale, offsetX, imgW),
                        mapY(first.x(), first.y(), needsSwap, scale, offsetY, imgH),
                        mapX(second.x(), second.y(), needsSwap, scale, offsetX, imgW),
                        mapY(second.x(), second.y(), needsSwap, scale, offsetY, imgH),
                        eyePaint);
            }
        }
    }

    private PyObject dictValue(PyObject dict, String key) {
        PyObject value = dict.callAttr("get", key);
        if (value == null) {
            throw new IllegalStateException("Missing Python result field: " + key);
        }
        return value;
    }

    private double optionalDoubleValue(PyObject dict, String key, double defaultValue) {
        PyObject value = dict.callAttr("get", key);
        return value == null ? defaultValue : value.toDouble();
    }

    private String optionalStringValue(PyObject dict, String key, String defaultValue) {
        PyObject value = dict.callAttr("get", key);
        return value == null ? defaultValue : value.toString();
    }

    private boolean optionalBooleanValue(PyObject dict, String key, boolean defaultValue) {
        PyObject value = dict.callAttr("get", key);
        return value == null ? defaultValue : value.toBoolean();
    }

    private int optionalIntValue(PyObject dict, String key, int defaultValue) {
        PyObject value = dict.callAttr("get", key);
        return value == null ? defaultValue : value.toInt();
    }

    private void setStatus(String title, String detail) {
        statusView.setText(title == null ? "" : title);
        detailView.setText(detail == null ? "" : detail);
    }

    private int intExtra(String key, int defaultValue) {
        return getIntent().getIntExtra(key, defaultValue);
    }

    private int intExtra(String key, int defaultValue, String... aliasKeys) {
        if (getIntent().hasExtra(key)) {
            return getIntent().getIntExtra(key, defaultValue);
        }
        for (String aliasKey : aliasKeys) {
            if (getIntent().hasExtra(aliasKey)) {
                return getIntent().getIntExtra(aliasKey, defaultValue);
            }
        }
        return defaultValue;
    }

    private float floatExtra(String key, float defaultValue) {
        return getIntent().getFloatExtra(key, defaultValue);
    }

    private float floatExtra(String key, float defaultValue, String... aliasKeys) {
        if (getIntent().hasExtra(key)) {
            return getIntent().getFloatExtra(key, defaultValue);
        }
        for (String aliasKey : aliasKeys) {
            if (getIntent().hasExtra(aliasKey)) {
                return getIntent().getFloatExtra(aliasKey, defaultValue);
            }
        }
        return defaultValue;
    }

    private String stringExtra(String key, String defaultValue) {
        String value = getIntent().getStringExtra(key);
        return value == null ? defaultValue : value;
    }

    private String stringExtra(String key, String defaultValue, String... aliasKeys) {
        String value = getIntent().getStringExtra(key);
        if (value != null) {
            return value;
        }
        for (String aliasKey : aliasKeys) {
            value = getIntent().getStringExtra(aliasKey);
            if (value != null) {
                return value;
            }
        }
        return value == null ? defaultValue : value;
    }

    private String choiceExtra(String key, String defaultValue, String[] choices, String... aliasKeys) {
        String value = stringExtra(key, defaultValue, aliasKeys);
        for (String choice : choices) {
            if (choice.equals(value)) {
                return value;
            }
        }
        throw new IllegalArgumentException("Invalid value for " + key + ": " + value);
    }

    private boolean booleanExtra(String key, boolean defaultValue) {
        return getIntent().getBooleanExtra(key, defaultValue);
    }

    private boolean booleanExtra(String key, boolean defaultValue, String... aliasKeys) {
        if (getIntent().hasExtra(key)) {
            return getIntent().getBooleanExtra(key, defaultValue);
        }
        for (String aliasKey : aliasKeys) {
            if (getIntent().hasExtra(aliasKey)) {
                return getIntent().getBooleanExtra(aliasKey, defaultValue);
            }
        }
        return defaultValue;
    }

    private boolean booleanExtra(String key, boolean defaultValue, boolean invertAlias, String... aliasKeys) {
        if (getIntent().hasExtra(key)) {
            return getIntent().getBooleanExtra(key, defaultValue);
        }
        for (String aliasKey : aliasKeys) {
            if (getIntent().hasExtra(aliasKey)) {
                boolean aliasValue = getIntent().getBooleanExtra(aliasKey, defaultValue);
                return invertAlias ? !aliasValue : aliasValue;
            }
        }
        return defaultValue;
    }

    private boolean hasAnyExtra(String... keys) {
        for (String key : keys) {
            if (getIntent().hasExtra(key)) {
                return true;
            }
        }
        return false;
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }
}
