import AsyncStorage from "@react-native-async-storage/async-storage";
import Constants from "expo-constants";
import * as Device from "expo-device";
import { Platform } from "react-native";

import api from "@/services/api";

const REGISTERED_PUSH_TOKEN_KEY = "registered_student_push_token";
const REGISTERED_PUBLIC_PUSH_TOKEN_KEY = "registered_public_push_token";
type NotificationModule = typeof import("expo-notifications");
type NotificationResponse = import("expo-notifications").NotificationResponse;
let notificationModule: Promise<NotificationModule> | null = null;

async function loadNotifications() {
  if (Platform.OS === "web" || Constants.appOwnership === "expo") return null;
  if (!notificationModule) {
    notificationModule = import("expo-notifications").then(notifications => {
      notifications.setNotificationHandler({
        handleNotification: async () => ({
          shouldShowBanner: true,
          shouldShowList: true,
          shouldPlaySound: true,
          shouldSetBadge: false,
        }),
      });
      return notifications;
    });
  }
  return notificationModule;
}

export async function registerStudentPushNotifications(welcomeOnLogin = false) {
  if (Platform.OS === "web" || !Device.isDevice) return false;
  const notifications = await loadNotifications();
  if (!notifications) return false;
  if (!(await AsyncStorage.getItem("access_token"))) return false;

  if (Platform.OS === "android") {
    await notifications.setNotificationChannelAsync("student-updates", {
      name: "Student updates",
      importance: notifications.AndroidImportance.HIGH,
      sound: "default",
    });
  }

  const permission = await notifications.getPermissionsAsync();
  const granted = permission.granted
    ? permission
    : await notifications.requestPermissionsAsync();
  if (!granted.granted) {
    console.warn("Push permission was not granted.");
    return false;
  }

  const projectId = Constants.easConfig?.projectId ?? Constants.expoConfig?.extra?.eas?.projectId;
  if (!projectId) {
    console.warn("Expo project ID is missing; push token cannot be created.");
    return false;
  }
  const token = (await notifications.getExpoPushTokenAsync({ projectId })).data;
  await api.post("notifications/push-token/", { token, platform: Platform.OS, welcome_on_login: welcomeOnLogin });
  await AsyncStorage.setItem(REGISTERED_PUSH_TOKEN_KEY, token);
  return true;
}

export async function registerPublicPushNotifications(publicSession: string, welcomeOnLogin = false) {
  if (Platform.OS === "web" || !Device.isDevice || !publicSession) return false;
  const notifications = await loadNotifications();
  if (!notifications) return false;
  if (Platform.OS === "android") {
    await notifications.setNotificationChannelAsync("student-updates", {
      name: "IIE updates", importance: notifications.AndroidImportance.HIGH, sound: "default",
    });
  }
  const permission = await notifications.getPermissionsAsync();
  const granted = permission.granted ? permission : await notifications.requestPermissionsAsync();
  if (!granted.granted) {
    console.warn("Push permission was not granted.");
    return false;
  }
  const projectId = Constants.easConfig?.projectId ?? Constants.expoConfig?.extra?.eas?.projectId;
  if (!projectId) {
    console.warn("Expo project ID is missing; push token cannot be created.");
    return false;
  }
  const token = (await notifications.getExpoPushTokenAsync({ projectId })).data;
  await api.post("notifications/public-push-token/", {
    token, platform: Platform.OS, public_session: publicSession, welcome_on_login: welcomeOnLogin,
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
  let disposed = false;
  let removeListener: (() => void) | undefined;
  const handled = new Set<string>();
  void loadNotifications().then(notifications => {
    if (!notifications || disposed) return;
    const open = (response: NotificationResponse) => {
    const notificationId = response.notification.request.identifier;
    if (handled.has(notificationId)) return;
    const data = response.notification.request.content.data;
    const route = data?.route;
    const allowedRoutes = new Set([
      "/announcement", "/studentdesk", "/feestatus", "/leavehistory",
      "/quizzes", "/challenge", "/welcome", "/materials",
      "/dashboard", "/home", "/support", "/course-documents",
    ]);
    if (typeof route !== "string" || !allowedRoutes.has(route)) return;
    handled.add(notificationId);
    const feeId = data?.feeId;
    const numericFeeId = Number(feeId);
    if (route === "/feestatus" && Number.isSafeInteger(numericFeeId) && numericFeeId > 0) {
      onRoute(`/feestatus?bill=1&feeId=${numericFeeId}`);
    } else if (route === "/welcome") {
      const module = data?.module;
      const allowedModules = new Set(["calendar", "gallery", "awards", "practice", "news", "announcement"]);
      if (typeof module === "string" && allowedModules.has(module)) {
        const params = new URLSearchParams({ module });
        const itemId = Number(data?.itemId);
        if (Number.isSafeInteger(itemId) && itemId > 0) params.set("itemId", String(itemId));
        if (module === "gallery" && (data?.mediaType === "photo" || data?.mediaType === "video")) params.set("mediaType", data.mediaType);
        onRoute(`/welcome?${params.toString()}`);
      } else onRoute(route);
    } else if (route === "/course-documents") {
      onRoute("/course-documents?mode=certificates");
    } else {
      onRoute(route);
    }
    void notifications.clearLastNotificationResponseAsync().catch(() => {});
    };
    const listener = notifications.addNotificationResponseReceivedListener(open);
    removeListener = () => listener.remove();
    notifications.getLastNotificationResponseAsync().then(response => {
      if (!disposed && response) open(response);
    }).catch(() => {});
  }).catch(error => console.warn("Notification listener unavailable:", error));
  return () => { disposed = true; removeListener?.(); };
}
