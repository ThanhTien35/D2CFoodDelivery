
package com.example.d2cfooddelivery

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import com.example.d2cfooddelivery.navigation.AppNavigation
import com.example.d2cfooddelivery.notification.NotificationRuntime
import com.example.d2cfooddelivery.ui.theme.D2CFoodDeliveryTheme

class MainActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        NotificationRuntime.ensureInitialized(applicationContext)
        enableEdgeToEdge()

        setContent {
            D2CFoodDeliveryTheme {
                Surface(
                    modifier = Modifier
                        .fillMaxSize()
                        .statusBarsPadding()
                        .navigationBarsPadding(),
                    color = MaterialTheme.colorScheme.background
                ) {
                    NotificationPermissionPromptOnce()
                    LocalNetworkPermissionGate {
                        AppNavigation()
                    }
                }
            }
        }
    }
}

@Composable
private fun NotificationPermissionPromptOnce() {
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return
    val context = LocalContext.current
    val launcher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestPermission()
    ) { _ -> }

    LaunchedEffect(Unit) {
        val granted = ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) ==
            PackageManager.PERMISSION_GRANTED
        if (!granted) {
            val prefs = context.getSharedPreferences("d2c_notification_prefs", Context.MODE_PRIVATE)
            val alreadyPrompted = prefs.getBoolean("notif_perm_prompted", false)
            if (!alreadyPrompted) {
                prefs.edit().putBoolean("notif_perm_prompted", true).apply()
                launcher.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
        }
    }
}

@Composable
fun LocalNetworkPermissionGate(content: @Composable () -> Unit) {
    val permission = "android.permission.ACCESS_LOCAL_NETWORK"
    val context = LocalContext.current
    val lifecycleOwner = androidx.lifecycle.compose.LocalLifecycleOwner.current

    // Only Android 16+ (API >= 36) requires ACCESS_LOCAL_NETWORK
    val isPermissionRequired = Build.VERSION.SDK_INT >= 36

    fun checkGranted(): Boolean {
        return !isPermissionRequired ||
            ContextCompat.checkSelfPermission(context, permission) == PackageManager.PERMISSION_GRANTED
    }

    var hasPermission by remember {
        mutableStateOf(checkGranted())
    }

    // Recheck permission status on Activity ON_RESUME
    DisposableEffect(lifecycleOwner) {
        val observer = androidx.lifecycle.LifecycleEventObserver { _, event ->
            if (event == androidx.lifecycle.Lifecycle.Event.ON_RESUME) {
                hasPermission = checkGranted()
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose {
            lifecycleOwner.lifecycle.removeObserver(observer)
        }
    }

    val launcher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestPermission()
    ) { granted ->
        hasPermission = granted
    }

    LaunchedEffect(Unit) {
        if (!hasPermission && isPermissionRequired) {
            launcher.launch(permission)
        }
    }

    if (hasPermission) {
        content()
    } else {
        Scaffold { innerPadding ->
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(innerPadding)
                    .padding(24.dp),
                contentAlignment = Alignment.Center
            ) {
                Column(
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.Center
                ) {
                    Text(
                        text = "🌐",
                        fontSize = 64.sp
                    )

                    Spacer(Modifier.height(16.dp))

                    Text(
                        text = "Cần quyền truy cập mạng nội bộ",
                        fontSize = 20.sp,
                        fontWeight = FontWeight.Bold,
                        textAlign = TextAlign.Center
                    )

                    Spacer(Modifier.height(12.dp))

                    Text(
                        text = "Ứng dụng cần quyền mạng nội bộ (ACCESS_LOCAL_NETWORK) để kết nối đến máy chủ FastAPI đang chạy trên máy tính (10.0.2.2:8000).",
                        textAlign = TextAlign.Center,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )

                    Spacer(Modifier.height(24.dp))

                    Button(
                        onClick = { launcher.launch(permission) },
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(50.dp)
                    ) {
                        Text("Cấp quyền mạng nội bộ")
                    }
                }
            }
        }
    }
}
