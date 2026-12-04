package lk.trd.smartpos.scanner

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.ColorStateList
import android.media.AudioManager
import android.media.ToneGenerator
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import android.util.Size
import android.view.KeyEvent
import android.view.View
import android.view.WindowManager
import android.widget.SeekBar
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.camera.core.Camera
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.core.content.ContextCompat
import com.google.mlkit.vision.barcode.BarcodeScannerOptions
import com.google.mlkit.vision.barcode.BarcodeScanning
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.common.InputImage
import lk.trd.smartpos.scanner.databinding.ActivityScanBinding
import org.json.JSONObject
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

/**
 * Camera screen. EXTRA_PAIR = true: scan the POS pairing QR. Otherwise scan product barcodes.
 * Extras: quantity stepper (x1..x99), zoom slider, beep / vibration, volume keys toggle the flash,
 * single-scan or continuous mode (set on the home screen).
 */
class ScanActivity : AppCompatActivity(), PosConnection.Listener {

    companion object {
        const val EXTRA_PAIR = "pair"
    }

    private lateinit var b: ActivityScanBinding
    private lateinit var executor: ExecutorService
    private var camera: Camera? = null
    private var torchOn = false
    private var pairMode = false
    private var finished = false
    private var lastWarn = 0L
    private var qty = 1
    private var tone: ToneGenerator? = null

    private val scanner by lazy {
        val formats = if (pairMode) intArrayOf(Barcode.FORMAT_QR_CODE) else intArrayOf(
            Barcode.FORMAT_EAN_13, Barcode.FORMAT_EAN_8, Barcode.FORMAT_UPC_A, Barcode.FORMAT_UPC_E,
            Barcode.FORMAT_CODE_128, Barcode.FORMAT_CODE_39, Barcode.FORMAT_QR_CODE
        )
        val first = formats[0]
        val rest = formats.drop(1).toIntArray()
        BarcodeScanning.getClient(BarcodeScannerOptions.Builder().setBarcodeFormats(first, *rest).build())
    }

    private val permission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        if (ok) startCamera() else showPermissionDenied()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        b = ActivityScanBinding.inflate(layoutInflater)
        setContentView(b.root)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        PosConnection.init(this)
        pairMode = intent.getBooleanExtra(EXTRA_PAIR, false)
        executor = Executors.newSingleThreadExecutor()
        try {
            tone = ToneGenerator(AudioManager.STREAM_MUSIC, 90)
        } catch (e: Exception) {
            tone = null
        }

        b.tvHint.text = if (pairMode) "Scan the QR code shown on the POS" else "Point the camera at a barcode"
        b.btnClose.setOnClickListener { finish() }
        b.btnTorch.setOnClickListener { toggleTorch() }
        if (pairMode) {
            b.tvLast.text = "Pair with POS"
            b.tvResult.text = "POS: Scanners page → QR code"
            b.rowTools.visibility = View.GONE
        } else {
            b.btnQtyMinus.setOnClickListener { setQty(qty - 1) }
            b.btnQtyPlus.setOnClickListener { setQty(qty + 1) }
            b.seekZoom.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                    camera?.cameraControl?.setLinearZoom(progress / 100f)
                }
                override fun onStartTrackingTouch(seekBar: SeekBar?) {}
                override fun onStopTrackingTouch(seekBar: SeekBar?) {}
            })
        }

        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            startCamera()
        } else {
            permission.launch(Manifest.permission.CAMERA)
        }
    }

    override fun onStart() {
        super.onStart()
        PosConnection.addListener(this)
        renderConnection()
    }

    override fun onStop() {
        PosConnection.removeListener(this)
        super.onStop()
    }

    override fun onDestroy() {
        executor.shutdown()
        try { scanner.close() } catch (e: Exception) { /* ignore */ }
        try { tone?.release() } catch (e: Exception) { /* ignore */ }
        super.onDestroy()
    }

    /** Volume keys switch the flashlight on/off. */
    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {
        if (keyCode == KeyEvent.KEYCODE_VOLUME_UP || keyCode == KeyEvent.KEYCODE_VOLUME_DOWN) {
            toggleTorch()
            return true
        }
        return super.onKeyDown(keyCode, event)
    }

    // ------------------------------------------------------------- camera
    private fun startCamera() {
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            try {
                val provider = future.get()
                val preview = Preview.Builder().build().also { it.setSurfaceProvider(b.previewView.surfaceProvider) }
                @Suppress("DEPRECATION")
                val analysis = ImageAnalysis.Builder()
                    .setTargetResolution(Size(1280, 720))
                    .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    .build()
                analysis.setAnalyzer(executor) { proxy -> analyze(proxy) }
                provider.unbindAll()
                camera = provider.bindToLifecycle(this, CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis)
                if (camera?.cameraInfo?.hasFlashUnit() != true) {
                    b.btnTorch.isEnabled = false
                    b.btnTorch.text = "No flash"
                }
            } catch (e: Exception) {
                Toast.makeText(this, "Camera error: ${e.message}", Toast.LENGTH_LONG).show()
            }
        }, ContextCompat.getMainExecutor(this))
    }

    @androidx.annotation.OptIn(androidx.camera.core.ExperimentalGetImage::class)
    private fun analyze(proxy: ImageProxy) {
        val media = proxy.image
        if (media == null || finished) {
            proxy.close()
            return
        }
        val input = InputImage.fromMediaImage(media, proxy.imageInfo.rotationDegrees)
        scanner.process(input)
            .addOnSuccessListener { codes ->
                codes.firstOrNull { !it.rawValue.isNullOrBlank() }?.rawValue?.let { onCode(it) }
            }
            .addOnCompleteListener { proxy.close() }
    }

    private fun toggleTorch() {
        val cam = camera ?: return
        if (cam.cameraInfo.hasFlashUnit()) {
            torchOn = !torchOn
            cam.cameraControl.enableTorch(torchOn)
            b.btnTorch.text = if (torchOn) "Flash: ON" else "Flash: OFF"
        }
    }

    private fun setQty(value: Int) {
        qty = value.coerceIn(1, 99)
        b.tvQty.text = "x$qty"
    }

    private fun beep(kind: Int) {
        if (AppSettings.beep) {
            try { tone?.startTone(kind, 140) } catch (e: Exception) { /* ignore */ }
        }
    }

    private fun showPermissionDenied() {
        b.tvHint.text = "Camera permission is required to scan"
        b.btnTorch.text = "Open settings"
        b.btnTorch.setOnClickListener {
            startActivity(
                Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", packageName, null))
            )
        }
    }

    // --------------------------------------------------------------- codes
    private fun onCode(raw: String) {
        if (finished) return
        if (pairMode) handlePairing(raw) else handleProduct(raw)
    }

    private fun handlePairing(raw: String) {
        try {
            val j = JSONObject(raw)
            require(j.optString("app") == "TRD-POS")
            val hostList = mutableListOf<String>()
            val arr = j.optJSONArray("hosts")
            if (arr != null) for (i in 0 until arr.length()) hostList.add(arr.getString(i))
            if (hostList.isEmpty()) hostList.add(j.getString("host"))
            val port = j.getInt("port")
            val token = j.getString("token")
            finished = true
            if (AppSettings.vibrate) vibrateShort(120)
            beep(ToneGenerator.TONE_PROP_ACK)
            PosConnection.pair(hostList, port, token)
            Toast.makeText(this, "Paired with POS at ${hostList[0]}", Toast.LENGTH_LONG).show()
            finish()
        } catch (e: Exception) {
            val now = System.currentTimeMillis()
            if (now - lastWarn > 2500) {
                lastWarn = now
                b.tvResult.text = "That is not a TRD POS pairing QR code"
            }
        }
    }

    private fun handleProduct(code: String) {
        val sentQty = qty
        when (PosConnection.submit(code, fromCamera = true, qty = sentQty)) {
            PosConnection.Submit.SENT -> {
                if (AppSettings.vibrate) vibrateShort()
                beep(ToneGenerator.TONE_PROP_BEEP)
                b.tvLast.text = if (sentQty > 1) "$code  ×$sentQty" else code
                b.tvResult.text = "Sent to POS …"
                setQty(1)
                if (!AppSettings.continuous) {          // single-scan mode: go back after one scan
                    finished = true
                    b.root.postDelayed({ finish() }, 700)
                }
            }
            PosConnection.Submit.NOT_CONNECTED -> {
                beep(ToneGenerator.TONE_PROP_NACK)
                b.tvLast.text = code
                b.tvResult.text = "Not connected - reconnecting. This scan was NOT sent."
            }
            else -> Unit   // duplicate or empty: ignore silently
        }
    }

    // ------------------------------------------------------------ listener
    private fun renderConnection() {
        val state = PosConnection.state
        val color = when (state) {
            PosConnection.State.CONNECTED -> R.color.green
            PosConnection.State.CONNECTING -> R.color.orange
            PosConnection.State.DISCONNECTED -> R.color.red
        }
        b.dot.backgroundTintList = ColorStateList.valueOf(ContextCompat.getColor(this, color))
        b.tvConn.text = PosConnection.message
    }

    override fun onState(state: PosConnection.State, message: String) = renderConnection()

    override fun onResult(barcode: String, found: Boolean, name: String, price: Double, message: String) {
        if (pairMode) return
        if (found) {
            b.tvResult.text = if (price == 0.0) "✓ $message" else "✓ $name  •  ${"%,.2f".format(price)}  •  $message"
        } else {
            if (AppSettings.vibrate) vibrateShort(250)
            beep(ToneGenerator.TONE_PROP_NACK)
            b.tvResult.text = "✗ Product not found in POS"
        }
    }
}
