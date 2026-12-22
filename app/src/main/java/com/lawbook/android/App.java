package com.lawbook.android;

import android.app.Application;

public class App extends Application {
    public static final String PREFS = "lawbook_prefs";
    public static final String KEY_FONT = "font_size";
    public static final String KEY_UPDATE_URL = "update_url";
    public static final String KEY_DATA_URL = "data_url";
    public static final String KEY_AUTO_CHECK = "auto_check";
    public static final String KEY_LAST_CHECK = "last_app_check";
    /** 本机已安装数据包的版本号（数据清单 dataVersion），用于判断是否需要后台更新 */
    public static final String KEY_DATA_VERSION = "data_version_saved";
    /** 上次后台数据更新成功的时间（yyyy-MM-dd HH:mm） */
    public static final String KEY_LAST_DATA_UPDATE = "last_data_update";
    /** 仅在 Wi-Fi 下后台下载数据包（默认开启，避免蜂窝流量消耗） */
    public static final String KEY_WIFI_ONLY = "wifi_only";
    /** 后台数据包下载进度 0-100（空表示当前没有在后台下载数据包） */
    public static final String KEY_DATA_PROGRESS = "data_progress";
    /** 后台数据包状态：downloading / verifying / installing / done / failed（空=空闲） */
    public static final String KEY_DATA_STATUS = "data_status";

    /** 默认版本清单地址：Gitee（国内）优先，GitHub raw 兜底，空格分隔逐个尝试 */
    public static final String DEFAULT_UPDATE_URL =
            "https://gitee.com/sudong22/lawbook-android/raw/main/update-channel/version.json"
                    + " https://raw.githubusercontent.com/pingan-sudong/lawbook-android/main/update-channel/version.json";

    /** 默认离线数据包直链（全量 laws.db，zip 内 laws.db）；留空时用户也可在设置里改 */
    public static final String DEFAULT_DATA_URL =
            "https://github.com/pingan-sudong/lawbook-android/releases/download/v1.0.14/lawbook-data-full-v1.0.14.zip";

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
