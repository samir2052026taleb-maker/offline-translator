plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

// The app version follows the Windows app (translator/__init__.py) so both share one release.
val appVersion: String = Regex("__version__ = \"([^\"]+)\"")
    .find(rootProject.file("../translator/__init__.py").readText())!!.groupValues[1]
val parts = appVersion.split(".").map { it.toInt() }

android {
    namespace = "com.samir.offlinetranslator"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.samir.offlinetranslator"
        minSdk = 24
        targetSdk = 35
        versionName = appVersion
        versionCode = parts[0] * 10000 + parts[1] * 100 + parts[2]
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a") }
    }

    // Signing key comes from the build machine's secrets (never stored in the repository).
    // Without it the APK is signed with the build machine's debug key.
    val keyFile = System.getenv("SIGNING_KEYSTORE_PATH")
    signingConfigs {
        if (keyFile != null) {
            create("release") {
                storeFile = file(keyFile)
                storePassword = System.getenv("SIGNING_STORE_PASSWORD")
                keyAlias = System.getenv("SIGNING_KEY_ALIAS")
                keyPassword = System.getenv("SIGNING_KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.findByName("release") ?: signingConfigs.getByName("debug")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures { compose = true }
    packaging { resources { excludes += "/META-INF/{AL2.0,LGPL2.1}" } }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.exifinterface:exifinterface:1.3.7")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-play-services:1.9.0")

    // Offline translation (models ~30 MB per language, downloaded once) and language detection
    implementation("com.google.mlkit:translate:17.0.3")
    implementation("com.google.mlkit:language-id:17.0.6")
    // Text reading from images (Tesseract 5)
    implementation("cz.adaptech.tesseract4android:tesseract4android:4.9.0")
    // Text from PDF files
    implementation("com.tom-roush:pdfbox-android:2.0.27.0")
}
