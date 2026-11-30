[app]
title = Tienda
package.name = tienda
package.domain = org.fabi
source.dir = .
source.include_exts = py,png,jpg
version = 1.0
requirements = python3,kivy,pyjnius,android,certifi
orientation = portrait
android.permissions = INTERNET,REQUEST_INSTALL_PACKAGES,QUERY_ALL_PACKAGES
android.api = 33
android.minapi = 21
android.ndk = 25b
android.ndk_api = 21
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True
p4a.branch = v2024.01.21

[buildozer]
log_level = 2
