
package com.dishii.zelda3;
import org.libsdl.app.SDLActivity;
import android.Manifest;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.widget.Toast;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.os.Environment;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.FileOutputStream;
import android.util.Log;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.ViewGroup;

//This class is the main SDLActivity and just sets up a bunch of default files
public class MainActivity extends SDLActivity {

    // โฟลเดอร์เก็บข้อมูลเกม: /storage/emulated/0/Zelda3 (เปิดดูด้วยแอปไฟล์ได้ทุกเครื่อง)
    // SDL_AndroidGetExternalStoragePath() เรียกเมธอดนี้ของ Activity จึงเปลี่ยนที่เก็บได้โดยไม่ต้องแก้โค้ด C
    private static final String DATA_FOLDER = "Zelda3";

    private boolean canUsePublicFolder() {
        if (Build.VERSION.SDK_INT >= 30) return Environment.isExternalStorageManager();
        if (Build.VERSION.SDK_INT >= 23)
            return checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE) == PackageManager.PERMISSION_GRANTED;
        return true;
    }

    @Override
    public File getExternalFilesDir(String type) {
        if (type == null && canUsePublicFolder() && isExternalStorageWritable()) {
            File dir = new File(Environment.getExternalStorageDirectory(), DATA_FOLDER);
            if (dir.isDirectory() || dir.mkdirs()) return dir;
        }
        return super.getExternalFilesDir(type);
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        // Android 11+: ขอสิทธิ์ "เข้าถึงไฟล์ทั้งหมด" ก่อน SDL เริ่ม ไม่งั้นจะ fallback ไป Android/data
        if (Build.VERSION.SDK_INT >= 30 && !Environment.isExternalStorageManager()) {
            try {
                startActivity(new Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
                        Uri.parse("package:" + getPackageName())));
            } catch (Exception e) {
                startActivity(new Intent(Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION));
            }
        }
        // Android 6-10: ขอสิทธิ์ที่เก็บข้อมูลแบบ popup ปกติ
        if (Build.VERSION.SDK_INT >= 23 && Build.VERSION.SDK_INT < 30
                && checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.WRITE_EXTERNAL_STORAGE,
                    Manifest.permission.READ_EXTERNAL_STORAGE}, 1001);
        }
        super.onCreate(savedInstanceState);

        // Draw beside the camera cutout instead of leaving a black bar
        if (Build.VERSION.SDK_INT >= 28) {
            android.view.WindowManager.LayoutParams lp = getWindow().getAttributes();
            lp.layoutInDisplayCutoutMode =
                    android.view.WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            getWindow().setAttributes(lp);
        }
        File dataDir = getExternalFilesDir(null);
        if (dataDir != null)
            Toast.makeText(this, "ที่เก็บข้อมูลเกม: " + dataDir.getAbsolutePath(), Toast.LENGTH_LONG).show();

        if (!mBrokenLibraries && mLayout != null) {
            touchControls = new TouchControls(this);
            mLayout.addView(touchControls, new ViewGroup.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        }

        // Check if external storage is available
        if (isExternalStorageWritable()) {
            // Get the root directory of the external storage
            File externalDir = getExternalFilesDir(null);

            if (externalDir != null) {

                // Create a file object for the config file
                File configFile = new File(externalDir, "zelda3.ini");

                File datNotice = new File(externalDir, "PLACE zelda3_assets.dat HERE");

                File saves_folder = new File(externalDir+ File.separator + "saves");

                File saves_ref_folder = new File(saves_folder + File.separator + "ref");

                // Check if the folder doesn't exist, then create it
                saves_folder.mkdirs();

                saves_ref_folder.mkdirs();


                //copy reference saves and config to external data dir so user can change if needed.

                try {
                    AssetCopyUtil.copyAssetsToExternal(this, "saves/ref", externalDir.getAbsolutePath() + "/saves/ref");
                    datNotice.createNewFile();
                    if (configFile.createNewFile()) {
                        InputStream inputStream;
                        try {
                            inputStream = getAssets().open("zelda3.ini");  // Replace with your actual asset file name
                        } catch (IOException e) {
                            e.printStackTrace();
                            return;
                        }
                        // Write configuration data to configFile
                        writeDataToFile(configFile,inputStream);
                    }
                } catch (IOException e) {
                    e.printStackTrace();
                }

            }
        }
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] perms, int[] results) {
        super.onRequestPermissionsResult(code, perms, results);
        if (code == 1001 && results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED)
            Toast.makeText(this, "ให้สิทธิ์แล้ว ปิดแอพแล้วเปิดใหม่เพื่อใช้โฟลเดอร์ Zelda3", Toast.LENGTH_LONG).show();
    }

    private TouchControls touchControls;

    // Hide the on-screen pad while a physical controller is in use; tap the screen to restore it
    @Override
    public boolean dispatchKeyEvent(KeyEvent event) {
        if (touchControls != null && KeyEvent.isGamepadButton(event.getKeyCode())) {
            touchControls.setShown(false);
        }
        return super.dispatchKeyEvent(event);
    }

    @Override
    public boolean dispatchGenericMotionEvent(MotionEvent event) {
        if (touchControls != null && (event.getSource() & InputDevice.SOURCE_JOYSTICK) == InputDevice.SOURCE_JOYSTICK
                && (Math.abs(event.getAxisValue(MotionEvent.AXIS_X)) > 0.5f
                || Math.abs(event.getAxisValue(MotionEvent.AXIS_Y)) > 0.5f
                || Math.abs(event.getAxisValue(MotionEvent.AXIS_HAT_X)) > 0.5f
                || Math.abs(event.getAxisValue(MotionEvent.AXIS_HAT_Y)) > 0.5f)) {
            touchControls.setShown(false);
        }
        return super.dispatchGenericMotionEvent(event);
    }

    // Never leave a button stuck down when the app loses focus
    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (touchControls != null && !hasFocus) {
            touchControls.release();
        }
    }

    private void writeDataToFile(File file,InputStream inputStream) {
        try {
            // Copy the content from the asset InputStream to the target file
            FileOutputStream outputStream = new FileOutputStream(file);
            byte[] buffer = new byte[1024];
            int length;
            while ((length = inputStream.read(buffer)) > 0) {
                outputStream.write(buffer, 0, length);
            }
            outputStream.close();
            inputStream.close();
        } catch (IOException e) {
            e.printStackTrace();
        }
    }
    // Check if external storage is available and writable
    private boolean isExternalStorageWritable() {
        String state = Environment.getExternalStorageState();
        return Environment.MEDIA_MOUNTED.equals(state);
    }
}
