import type { CapacitorConfig } from "@capacitor/cli";

const lanDebug = process.env.WILLOW_ANDROID_LAN === "1";
const config: CapacitorConfig = {
  appId: "com.ruitai.smartunderwriting",
  appName: "瑞泰智核保",
  webDir: "dist",
  server: {
    androidScheme: lanDebug ? "http" : "https",
    cleartext: lanDebug,
  },
};

export default config;
