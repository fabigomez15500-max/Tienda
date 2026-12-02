[app]
title = Tienda
package.name = tienda
package.domain = org.fabi
source.dir = .
source.include_exts = py,png,jpg
version = 1.1
requirements = python3,kivy,pyjnius,android,certifi
orientation = portrait
android.permissions = INTERNET,REQUEST_INSTALL_PACKAGES,QUERY_ALL_PACKAGES
android.api = 33
android.minapi = 21
android.ndk = 25b
android.ndk_api = 21
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True
android.manifest.intent_filters = intent_filters.xml
p4a.branch = v2024.01.21

[buildozer]
log_level = 2
