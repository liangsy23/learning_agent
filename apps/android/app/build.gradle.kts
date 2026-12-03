plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

val mathAssets = tasks.register<Sync>("prepareMathAssets") {
    from("../../web/node_modules/katex/dist") {
        include("katex.min.js", "katex.min.css", "fonts/*.woff2", "fonts/*.woff", "fonts/*.ttf")
    }
    from("../../web/node_modules/katex/LICENSE")
    into(layout.buildDirectory.dir("generated/mathAssets/math"))
}
tasks.configureEach { if (name.startsWith("merge") && name.endsWith("Assets")) dependsOn(mathAssets) }

android {
    namespace = "dev.learning.agent"
    compileSdk = 35
    defaultConfig {
        applicationId = "dev.learning.agent.lan"
        minSdk = 26
        targetSdk = 35
        versionCode = 4
        versionName = "0.4.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }
    sourceSets.getByName("main").assets.srcDir("../../../shared")
    sourceSets.getByName("main").assets.srcDir(layout.buildDirectory.dir("generated/mathAssets"))
    buildFeatures { compose = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation(platform("androidx.compose:compose-bom:2024.12.01"))
    implementation("androidx.compose.material3:material3")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    androidTestImplementation(platform("androidx.compose:compose-bom:2024.12.01"))
    androidTestImplementation("androidx.compose.ui:ui-test-junit4")
    androidTestImplementation("androidx.test:runner:1.6.2")
}
