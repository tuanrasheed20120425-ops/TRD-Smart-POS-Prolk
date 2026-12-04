package lk.trd.smartpos.scanner

import android.content.Intent
import android.content.res.ColorStateList
import android.os.Bundle
import android.view.inputmethod.EditorInfo
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.recyclerview.widget.LinearLayoutManager
import lk.trd.smartpos.scanner.databinding.ActivityMainBinding

class MainActivity : AppCompatActivity(), PosConnection.Listener {

    private lateinit var b: ActivityMainBinding
    private val adapter = HistoryAdapter()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        b = ActivityMainBinding.inflate(layoutInflater)
        setContentView(b.root)
        PosConnection.init(this)

        b.swBeep.isChecked = AppSettings.beep
        b.swVibrate.isChecked = AppSettings.vibrate
        b.swContinuous.isChecked = AppSettings.continuous
        b.swBeep.setOnCheckedChangeListener { _, on -> AppSettings.beep = on }
        b.swVibrate.setOnCheckedChangeListener { _, on -> AppSettings.vibrate = on }
        b.swContinuous.setOnCheckedChangeListener { _, on -> AppSettings.continuous = on }

        b.rvHistory.layoutManager = LinearLayoutManager(this)
        b.rvHistory.adapter = adapter

        b.btnPair.setOnClickListener { openScanner(pair = true) }
        b.btnScan.setOnClickListener {
            if (!PosConnection.isPaired) {
                Toast.makeText(this, "Pair with the POS first (scan its QR code)", Toast.LENGTH_LONG).show()
                openScanner(pair = true)
            } else {
                if (PosConnection.state == PosConnection.State.DISCONNECTED) PosConnection.connect()
                openScanner(pair = false)
            }
        }
        b.btnConnect.setOnClickListener {
            if (PosConnection.wantsConnection || PosConnection.state != PosConnection.State.DISCONNECTED) {
                PosConnection.disconnect()
            } else {
                PosConnection.connect()
            }
        }
        b.btnSend.setOnClickListener { sendManual() }
        b.etManual.setOnEditorActionListener { _, action, _ ->
            if (action == EditorInfo.IME_ACTION_SEND) { sendManual(); true } else false
        }
        b.tvClear.setOnClickListener {
            ScanHistory.clear()
            refreshHistory()
        }
    }

    override fun onStart() {
        super.onStart()
        PosConnection.addListener(this)
        render()
        refreshHistory()
    }

    override fun onStop() {
        PosConnection.removeListener(this)
        super.onStop()
    }

    private fun openScanner(pair: Boolean) {
        startActivity(Intent(this, ScanActivity::class.java).putExtra(ScanActivity.EXTRA_PAIR, pair))
    }

    private fun sendManual() {
        val code = b.etManual.text?.toString().orEmpty()
        when (PosConnection.submit(code, fromCamera = false)) {
            PosConnection.Submit.SENT -> {
                b.etManual.setText("")
                if (AppSettings.vibrate) vibrateShort()
            }
            PosConnection.Submit.NOT_CONNECTED ->
                Toast.makeText(this, "Not connected to the POS", Toast.LENGTH_SHORT).show()
            PosConnection.Submit.DUPLICATE ->
                Toast.makeText(this, "Duplicate ignored", Toast.LENGTH_SHORT).show()
            PosConnection.Submit.EMPTY ->
                Toast.makeText(this, "Type a barcode first", Toast.LENGTH_SHORT).show()
        }
        refreshHistory()
    }

    private fun refreshHistory() {
        val list = ScanHistory.all()
        adapter.submit(list)
        b.tvEmpty.visibility = if (list.isEmpty()) android.view.View.VISIBLE else android.view.View.GONE
    }

    private fun render() {
        val state = PosConnection.state
        val color = when (state) {
            PosConnection.State.CONNECTED -> R.color.green
            PosConnection.State.CONNECTING -> R.color.orange
            PosConnection.State.DISCONNECTED -> R.color.sub
        }
        b.statusDot.backgroundTintList = ColorStateList.valueOf(ContextCompat.getColor(this, color))
        b.tvStatus.text = when (state) {
            PosConnection.State.CONNECTED -> "Connected"
            PosConnection.State.CONNECTING ->
                if (PosConnection.failing) "Can't reach the POS - retrying…" else "Connecting…"
            PosConnection.State.DISCONNECTED -> "Not connected"
        }
        val hint = if (state == PosConnection.State.CONNECTING && PosConnection.failing)
            "\n\nCheck: phone and PC are on the same Wi-Fi, the POS app is open, and on the PC press " +
                "'Allow phone connections' (POS > Scanners page)." else ""
        b.tvServer.text = if (PosConnection.isPaired)
            "${PosConnection.message}\nPOS: ${PosConnection.allHosts}:${PosConnection.port}$hint"
        else "Tap 'Pair via QR' and scan the QR code on the POS (Scanners page)."
        val active = state != PosConnection.State.DISCONNECTED
        b.btnConnect.text = if (active) "Disconnect" else "Reconnect"
        b.btnConnect.isEnabled = PosConnection.isPaired
        b.btnPair.text = if (PosConnection.isPaired) "Re-pair via QR" else "Pair via QR"
    }

    override fun onState(state: PosConnection.State, message: String) = render()

    override fun onResult(barcode: String, found: Boolean, name: String, price: Double, message: String) =
        refreshHistory()
}
