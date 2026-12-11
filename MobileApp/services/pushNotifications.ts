import AsyncStorage from "@react-native-async-storage/async-storage";
import Constants from "expo-constants";
import * as Device from "expo-device";
import * as Notifications from "expo-notifications";
import { Platform } from "react-native";

import api from "@/services/api";

const REGISTERED_PUSH_TOKEN_KEY = "registered_student_push_token";
const REGISTERED_PUBLIC_PUSH_TOKEN_KEY = "registered_public_push_token";

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: true,
    shouldSetBadge: false,
  }),
});

export async function registerStudentPushNotifications() {
  if (Platform.OS === "web" || !Device.isDevice) return false;
  if (Constants.appOwnership === "expo") {
    console.info("Remote push requires a development build; Expo Go does not support it.");
    return false;
  }
  if (!(await AsyncStorage.getItem("access_token"))) return false;

  if (Platform.OS === "android") {
    await Notifications.setNotificationChannelAsync("student-updates", {
      name: "Student updates",
      importance: Notifications.AndroidImportance.HIGH,
      sound: "default",
    });
  }

  const permission = await Notifications.getPermissionsAsync();
  const granted = permission.granted
    ? permission
    : await Notifications.requestPermissionsAsync();
  if (!granted.granted) {
    console.warn("Push permission was not granted.");
    return false;
  }

  const projectId = Constants.easConfig?.projectId ?? Constants.expoConfig?.extra?.eas?.projectId;
  if (!projectId) {
    console.warn("Expo project ID is missing; push token cannot be created.");
    return false;
  }
  const token = (await Notifications.getExpoPushTokenAsync({ projectId })).data;
  await api.post("notifications/push-token/", { token, platform: Platform.OS });
  await AsyncStorage.setItem(REGISTERED_PUSH_TOKEN_KEY, token);
  return true;
}

export async function registerPublicPushNotifications(publicSession: string) {
  if (Platform.OS === "web" || !Device.isDevice || !publicSession) return false;
  if (Constants.appOwnership === "expo") {
    console.info("Remote push requires a development build; Expo Go does not support it.");
    return false;
  }
  if (Platform.OS === "android") {
    await Notifications.setNotificationChannelAsync("student-updates", {
      name: "IIE updates", importance: Notifications.AndroidImportance.HIGH, sound: "default",
    });
  }
  const permission = await Notifications.getPermissionsAsync();
  const granted = permission.granted ? permission : await Notifications.requestPermissionsAsync();
  if (!granted.granted) {
    console.warn("Push permission was not granted.");
    return false;
  }
  const projectId = Constants.easConfig?.projectId ?? Constants.expoConfig?.extra?.eas?.projectId;
  if (!projectId) {
    console.warn("Expo project ID is missing; push token cannot be created.");
    return false;
  }
  const token = (await Notifications.getExpoPushTokenAsync({ projectId })).data;
  await api.post("notifications/public-push-token/", {
    token, platform: Platform.OS, public_session: publicSession,
  });
  await AsyncStorage.setItem(REGISTERED_PUBLIC_PUSH_TOKEN_KEY, token);
  return true;
}

export async function unregisterPublicPushNotifications(publicSession: string) {
  const token = await AsyncStorage.getItem(REGISTERED_PUBLIC_PUSH_TOKEN_KEY);
  if (!token) return;
  try {
    await api.delete("notifications/public-push-token/", {
      data: { token, public_session: publicSession },
    });
  } finally {
    await AsyncStorage.removeItem(REGISTERED_PUBLIC_PUSH_TOKEN_KEY);
  }
}

export async function unregisterStudentPushNotifications() {
  const token = await AsyncStorage.getItem(REGISTERED_PUSH_TOKEN_KEY);
  if (!token) return;
  try {
    await api.delete("notifications/push-token/", { data: { token } });
  } finally {
    await AsyncStorage.removeItem(REGISTERED_PUSH_TOKEN_KEY);
  }
}

export function subscribeToStudentPushTaps(onRoute: (route: string) => void) {
  const open = (response: Notifications.NotificationResponse) => {
    const route = response.notification.request.content.data?.route;
    const allowedRoutes = new Set([
      "/announcement", "/studentdesk", "/feestatus", "/leavehistory",
      "/quizzes", "/challenge", "/welcome",
      "/dashboard",
    ]);
    if (typeof route !== "string" || !allowedRoutes.has(route)) return;
    const feeId = response.notification.request.content.data?.feeId;
    const numericFeeId = Number(feeId);
    if (route === "/feestatus" && Number.isSafeInteger(numericFeeId) && numericFeeId > 0) {
      onRoute(`/feestatus?bill=1&feeId=${numericFeeId}`);
    } else if (route === "/welcome") {
      const module = response.notification.request.content.data?.module;
      onRoute(module === "calendar" || module === "gallery" || module === "practice" ? `/welcome?module=${module}` : route);
    } else {
      onRoute(route);
    }
  };
  const listener = Notifications.addNotificationResponseReceivedListener(open);
  Notifications.getLastNotificationResponseAsync().then(response => {
    if (response) open(response);
  }).catch(() => {});
  return () => listener.remove();
}
