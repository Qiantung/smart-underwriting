import type { CapacitorConfig } from "@capacitor/cli";

const config: CapacitorConfig = {
  appId: "com.ruitai.smartunderwriting",
  appName: "瑞泰智核保",
  webDir: "dist",
  server: {
    androidScheme: "https",
  },
};

export default config;
