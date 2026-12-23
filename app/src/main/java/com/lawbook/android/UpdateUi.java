package com.lawbook.android;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.ProgressDialog;
import android.content.Intent;
import android.net.Uri;

/** 版本检查相关的统一交互：可取消的等待框、失败后的重试/手动下载引导。 */
public final class UpdateUi {

    /** 国内 Gitee 发布页（手动下载最新 APK）。 */
    public static final String GITEE_RELEASES =
            "https://gitee.com/sudong22/lawbook-android/releases";

    private UpdateUi() {}

    /** 创建并显示可取消的“正在检查”进度框（点返回键可取消，避免弱网下被长时间卡住）。 */
    public static ProgressDialog checking(Activity activity) {
        ProgressDialog pd = new ProgressDialog(activity);
        pd.setMessage("正在检查新版本…");
        pd.setCancelable(true);
        pd.setCanceledOnTouchOutside(false);
        pd.show();
        return pd;
    }

    public static void dismissIfShowing(ProgressDialog pd) {
        if (pd != null && pd.isShowing()) {
            pd.dismiss();
        }
    }

    /** 检查失败弹窗：可重试，或跳转发布页手动下载。 */
    public static void showCheckError(Activity activity, String detail, Runnable retry) {
        if (activity == null || activity.isFinishing() || activity.isDestroyed()) return;
        String msg = "无法获取版本信息。";
        if (detail != null && !detail.trim().isEmpty()) {
            msg += "\n" + detail.trim();
        }
        msg += "\n\n可稍后重试，或直接到发布页下载最新安装包。";
        new AlertDialog.Builder(activity)
                .setTitle("检查更新失败")
                .setMessage(msg)
                .setPositiveButton("重试", (d, w) -> {
                    if (retry != null) retry.run();
                })
                .setNegativeButton("手动下载", (d, w) -> openReleases(activity))
                .setNeutralButton("取消", null)
                .show();
    }

    public static void openReleases(Activity activity) {
        try {
            activity.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(GITEE_RELEASES)));
        } catch (Exception ignored) {
            // 没有可处理该链接的浏览器时静默忽略
        }
    }
}
