import { Platform } from "react-native";
import { getPermissionsAsync, requestPermissionsAsync } from "expo-notifications/build/NotificationPermissions";
import { setNotificationHandler } from "expo-notifications/build/NotificationsHandler";
import scheduleNotificationAsync from "expo-notifications/build/scheduleNotificationAsync";
import setNotificationChannelAsync from "expo-notifications/build/setNotificationChannelAsync";
import { AndroidImportance } from "expo-notifications/build/NotificationChannelManager.types";

let handlerReady = false;

export async function showLoginWelcomeNotification(name: string, isStudent: boolean) {
  if (Platform.OS === "web") return false;

  // Local-only entry points avoid Expo Go's unsupported remote-push registration.
  if (!handlerReady) {
    setNotificationHandler({
      handleNotification: async () => ({
        shouldShowBanner: true,
        shouldShowList: true,
        shouldPlaySound: true,
        shouldSetBadge: false,
      }),
    });
    handlerReady = true;
  }

  if (Platform.OS === "android") {
    await setNotificationChannelAsync("student-updates", {
      name: "IIE updates", importance: AndroidImportance.HIGH, sound: "default",
    });
  }

  const current = await getPermissionsAsync();
  const permission = current.granted ? current : await requestPermissionsAsync();
  if (!permission.granted) return false;

  const firstName = name.trim().split(/\s+/)[0];
  await scheduleNotificationAsync({
    content: {
      title: firstName ? `Welcome to IIE Pulse, ${firstName}!` : "Welcome to IIE Pulse!",
      body: isStudent
        ? "You're signed in. Continue your learning journey with IIE."
        : "You're signed in. Explore skillset practice and the latest IIE updates.",
      sound: "default",
      data: { route: "/welcome" },
      ...(Platform.OS === "android" ? { channelId: "student-updates" } : {}),
    },
    trigger: null,
  });
  return true;
}
