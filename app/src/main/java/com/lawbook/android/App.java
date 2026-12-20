package com.lawbook.android;

import android.app.Application;

public class App extends Application {
    public static final String PREFS = "lawbook_prefs";
    public static final String KEY_FONT = "font_size";
    public static final String KEY_UPDATE_URL = "update_url";
    public static final String KEY_DATA_URL = "data_url";
    public static final String KEY_AUTO_CHECK = "auto_check";
    public static final String KEY_LAST_CHECK = "last_app_check";

    /** 默认版本清单地址：与本仓库 update-channel/version.json 对应 */
    public static final String DEFAULT_UPDATE_URL =
            "https://raw.githubusercontent.com/pingan-sudong/lawbook-android/main/update-channel/version.json";

    private static App instance;

    @Override
    public void onCreate() {
        super.onCreate();
        instance = this;
    }

    public static App get() {
        return instance;
    }

    public static String pref(String key, String def) {
        return instance.getSharedPreferences(PREFS, MODE_PRIVATE).getString(key, def);
    }

    public static void setPref(String key, String value) {
        instance.getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString(key, value).apply();
    }

    public static boolean prefBool(String key, boolean def) {
        return instance.getSharedPreferences(PREFS, MODE_PRIVATE).getBoolean(key, def);
    }

    public static void setPrefBool(String key, boolean value) {
        instance.getSharedPreferences(PREFS, MODE_PRIVATE).edit().putBoolean(key, value).apply();
    }
}
