plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

// The phone app runs the desktop app's own Python and page from the repo root, unchanged.
val shared: File = rootDir.parentFile
val appVersion = Regex("""VERSION = "(.+?)"""").find(File(shared, "efc_app.py").readText())!!.groupValues[1]
// Copied at configuration time so it is always in place before Chaquopy packs the Python sources.
val pySrc = layout.buildDirectory.dir("efc-python").get().asFile
sync {
    from(shared) { include("efc_app.py", "easy_filer_cleaner.py", "efc_ui.html", "icon_preview.png") }
    into(pySrc)
}

android {
    namespace = "com.jamlols.easyfilercleaner"
    compileSdk = 35
    defaultConfig {
        applicationId = "com.jamlols.easyfilercleaner"
        minSdk = 24
        targetSdk = 35
        versionName = appVersion
        versionCode = appVersion.split(".").fold(0) { n, part -> n * 100 + part.toInt() }  // 1.0.16 -> 10016
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") }
    }
    // Updates only install over the old app when every release is signed with the same key:
    // GitHub secrets give the release build its keystore; without them it falls back to the debug key.
    val keystore = System.getenv("EFC_KEYSTORE")
    signingConfigs {
        create("release") {
            if (keystore != null) {
                storeFile = file(keystore)
                storePassword = System.getenv("EFC_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("EFC_KEY_ALIAS") ?: "efc"
                keyPassword = System.getenv("EFC_KEYSTORE_PASSWORD")
            }
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName(if (keystore != null) "release" else "debug")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    lint { checkReleaseBuilds = false }  // all-files access is flagged for Play Store apps; this one is installed from GitHub
}

chaquopy {
    defaultConfig { version = "3.13" }
    sourceSets.getByName("main") { setSrcDirs(listOf("src/main/python", pySrc)) }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.activity:activity-ktx:1.9.3")
}
