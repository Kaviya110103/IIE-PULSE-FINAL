import { Tabs, useGlobalSearchParams, usePathname, useRouter } from "expo-router";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ActivityIndicator, AppState, BackHandler, Modal, PanResponder, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";
import AsyncStorage from "@react-native-async-storage/async-storage";
import * as WebBrowser from "expo-web-browser";
import { useStudentAuthGuard } from "@/hooks/use-student-auth-guard";
import api from "@/services/api";
import { registerPublicPushNotifications, registerStudentPushNotifications, subscribeToStudentPushTaps } from "@/services/pushNotifications";

const HOME_PATH = "/welcome";
const NO_SWIPE_PATHS = new Set(["/", HOME_PATH, "/dashboard", "/loginform", "/walkthrough", "/register", "/public-overview"]);
const DETAIL_BACK_PATHS = new Set(["/material-viewer", "/zip-viewer"]);
const MATERIAL_READING_PATHS = new Set(["/materials", "/material-viewer", "/zip-viewer", "/library"]);
const INACTIVITY_LIMIT = 5 * 60 * 1000;
const STUDENT_FEEDBACK_FORM_URL = "https://docs.google.com/forms/d/e/1FAIpQLScO29CvpRNB0057OxNROPr0IVPH6dAZZpueHFRRespT0g1E_A/viewform";
const STUDENT_FEEDBACK_INTERVAL_MS = 20 * 24 * 60 * 60 * 1000;
const STUDENT_FEEDBACK_LAST_PROMPT_KEY = "iie_student_feedback_last_prompt_at";

const drawerItems: Array<{
  key: string;
  label: string;
  icon: keyof typeof Ionicons.glyphMap;
  route?: string;
  module?: string;
}> = [
  { key: "overview", label: "Overview", icon: "grid-outline", route: "/home" },
  { key: "student-desk", label: "Student Desk", icon: "desktop-outline", route: "/studentdesk" },
  { key: "daily-activity", label: "Daily Activity", icon: "flash-outline", route: "/challenge" },
  { key: "tests", label: "Tests", icon: "school-outline", route: "/quizzes" },
  { key: "practice", label: "Practice Your Skillset", icon: "clipboard-outline", module: "practice" },
  { key: "calendar", label: "Calendar", icon: "calendar-outline", module: "calendar" },
  { key: "materials", label: "Materials", icon: "book-outline", route: "/(tabs)/materials" },
  { key: "reports", label: "Reports", icon: "document-text-outline", route: "/course-documents?mode=reports" },
  { key: "certificates", label: "Certificates", icon: "ribbon-outline", route: "/course-documents?mode=certificates" },
  { key: "fee-status", label: "Fee Status", icon: "cash-outline", route: "/feestatus" },
  { key: "support", label: "Support", icon: "help-buoy-outline", route: "/support" },
  { key: "gallery", label: "Gallery", icon: "image-outline", module: "gallery" },
  { key: "awards", label: "Awards", icon: "trophy-outline", module: "awards" },
  { key: "news", label: "News", icon: "newspaper-outline", module: "news" },
  { key: "referral", label: "Referral", icon: "person-add-outline", module: "referral" },
  { key: "contact", label: "Contact Us", icon: "business-outline", module: "contact" },
];

export default function TabsLayout() {
  const router = useRouter();
  const pathname = usePathname();
  const authReady = useStudentAuthGuard();
  const pushRegisteredFor = useRef<string | null>(null);
  useEffect(() => {
    if (!authReady) return;
    let cancelled = false;
    let registering = false;
    const register = async () => {
      if (registering) return;
      registering = true;
      try {
    const [[, access], [, studentPk], [, guestRaw]] = await AsyncStorage.multiGet(["access_token", "student_pk", "guest_session"]);
      if (cancelled) return;
      if (!access || !studentPk) {
        const guest = guestRaw ? JSON.parse(guestRaw) : null;
        if (!guest?.public_session || !guest?.username) {
          pushRegisteredFor.current = null;
          return;
        }
        const key = `public:${guest.username}`;
        if (pushRegisteredFor.current === key) return;
        const registered = await registerPublicPushNotifications(guest.public_session);
        if (!cancelled && registered) pushRegisteredFor.current = key;
        return;
      }
      if (pushRegisteredFor.current === studentPk) return;
      const registered = await registerStudentPushNotifications();
      if (!cancelled && registered) pushRegisteredFor.current = studentPk;
      } catch (error) {
        console.warn("Push registration failed; will retry:", error);
      } finally { registering = false; }
    };
    register();
    const retry = setInterval(register, 60000);
    const foreground = AppState.addEventListener("change", state => {
      if (state === "active") register();
    });
    return () => { cancelled = true; clearInterval(retry); foreground.remove(); };
  }, [authReady, pathname]);
  useEffect(() => {
    if (!authReady) return;
    return subscribeToStudentPushTaps(route => router.push(route as any));
  }, [authReady, router]);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [activityUnread, setActivityUnread] = useState(false);
  useEffect(() => {
    if (!authReady || !drawerOpen) return;
    let alive = true;
    const check = () => api.get("daily-activity/inbox/").then(r => {
      if (alive) setActivityUnread(r.data.unread.length > 0);
    }).catch(() => {});
    check();
    const timer = setInterval(check, 30000);
    return () => { alive = false; clearInterval(timer); };
  }, [authReady, drawerOpen]);
  const [feedbackVisible, setFeedbackVisible] = useState(false);
  const inactivityTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const feedbackTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const backgroundedAtRef = useRef<number | null>(null);
  const loggingOutRef = useRef(false);
  const { mode, returnTo } = useGlobalSearchParams<{ mode?: string; returnTo?: string }>();
  const routeMode = Array.isArray(mode) ? mode[0] : mode;
  const returnRoute = Array.isArray(returnTo) ? returnTo[0] : returnTo;
  const canGoHome = !NO_SWIPE_PATHS.has(pathname);
  const showAppHeader = canGoHome && authReady;
  const showEdgeSwipeZone = canGoHome && authReady && !MATERIAL_READING_PATHS.has(pathname);

  const clearFeedbackTimer = useCallback(() => {
    if (feedbackTimerRef.current) {
      clearTimeout(feedbackTimerRef.current);
      feedbackTimerRef.current = null;
    }
  }, []);

  const scheduleFeedbackPrompt = useCallback((delay = STUDENT_FEEDBACK_INTERVAL_MS) => {
    clearFeedbackTimer();
    feedbackTimerRef.current = setTimeout(() => {
      setFeedbackVisible(true);
    }, delay);
  }, [clearFeedbackTimer]);

  const markFeedbackPromptSeen = useCallback(async () => {
    await AsyncStorage.setItem(STUDENT_FEEDBACK_LAST_PROMPT_KEY, String(Date.now()));
    setFeedbackVisible(false);
    scheduleFeedbackPrompt();
  }, [scheduleFeedbackPrompt]);

  const openFeedbackForm = useCallback(async () => {
    await markFeedbackPromptSeen();
    WebBrowser.openBrowserAsync(STUDENT_FEEDBACK_FORM_URL);
  }, [markFeedbackPromptSeen]);

  useEffect(() => {
    if (feedbackVisible) {
      openFeedbackForm();
    }
  }, [feedbackVisible, openFeedbackForm]);

  const logoutForInactivity = useCallback(async () => {
    if (loggingOutRef.current) return;
    const access = await AsyncStorage.getItem("access_token");
    if (!access) return;

    loggingOutRef.current = true;
    if (inactivityTimerRef.current) {
      clearTimeout(inactivityTimerRef.current);
      inactivityTimerRef.current = null;
    }

    try {
      const refresh = await AsyncStorage.getItem("refresh_token");
      await api.post("auth/logout/", { refresh });
    } catch {
      // Backend stale-session cleanup still closes inactive monitoring records.
    } finally {
      await AsyncStorage.setItem("session_paused", "true");
      loggingOutRef.current = false;
      router.replace("/dashboard" as any);
    }
  }, [router]);

  const resetInactivityTimer = useCallback(async () => {
    if (MATERIAL_READING_PATHS.has(pathname)) {
      if (inactivityTimerRef.current) {
        clearTimeout(inactivityTimerRef.current);
        inactivityTimerRef.current = null;
      }
      return;
    }

    const access = await AsyncStorage.getItem("access_token");
    if (!access) return;

    if (inactivityTimerRef.current) clearTimeout(inactivityTimerRef.current);
    inactivityTimerRef.current = setTimeout(() => {
      logoutForInactivity();
    }, INACTIVITY_LIMIT);
  }, [logoutForInactivity, pathname]);

  const openDrawerItem = (item: (typeof drawerItems)[number]) => {
    setDrawerOpen(false);
    if (item.route) {
      router.replace(item.route as any);
      return;
    }
    if (item.module) {
      router.replace({ pathname: "/welcome", params: { module: item.module } } as any);
    }
  };

  const goBackTarget = () => {
    if (DETAIL_BACK_PATHS.has(pathname)) {
      router.replace((returnRoute || "/materials") as any);
      return;
    }

    if (pathname === "/app") {
      if (routeMode === "practice") {
        router.replace({ pathname: "/welcome", params: { module: "practice" } } as any);
        return;
      }
      router.replace("/quizzes" as any);
      return;
    }

    router.replace(HOME_PATH as any);
  };

  useEffect(() => {
    setDrawerOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!authReady) return;
    let cancelled = false;

    const scheduleInitialFeedbackPrompt = async () => {
      const access = await AsyncStorage.getItem("access_token");
      if (!access || cancelled) return;

      const lastRaw = await AsyncStorage.getItem(STUDENT_FEEDBACK_LAST_PROMPT_KEY);
      const lastPromptAt = Number(lastRaw || 0);
      const elapsed = Date.now() - lastPromptAt;
      const delay = lastPromptAt ? Math.max(STUDENT_FEEDBACK_INTERVAL_MS - elapsed, 0) : STUDENT_FEEDBACK_INTERVAL_MS;

      scheduleFeedbackPrompt(delay);
    };

    scheduleInitialFeedbackPrompt();

    return () => {
      cancelled = true;
      clearFeedbackTimer();
    };
  }, [authReady, clearFeedbackTimer, scheduleFeedbackPrompt]);

  useEffect(() => {
    const subscription = BackHandler.addEventListener("hardwareBackPress", () => {
      if (!canGoHome) return false;
      goBackTarget();
      return true;
    });

    return () => subscription.remove();
  }, [canGoHome, pathname, returnRoute, routeMode]);

  useEffect(() => {
    if (!authReady) return;
    resetInactivityTimer();

    const subscription = AppState.addEventListener("change", (state) => {
      if (MATERIAL_READING_PATHS.has(pathname)) {
        if (inactivityTimerRef.current) {
          clearTimeout(inactivityTimerRef.current);
          inactivityTimerRef.current = null;
        }
        return;
      }

      if (state === "background" || state === "inactive") {
        backgroundedAtRef.current = Date.now();
        if (inactivityTimerRef.current) {
          clearTimeout(inactivityTimerRef.current);
        }
        inactivityTimerRef.current = setTimeout(() => {
          logoutForInactivity();
        }, INACTIVITY_LIMIT);
        return;
      }

      if (state === "active") {
        const backgroundedAt = backgroundedAtRef.current;
        backgroundedAtRef.current = null;

        if (backgroundedAt && Date.now() - backgroundedAt >= INACTIVITY_LIMIT) {
          logoutForInactivity();
          return;
        }

        resetInactivityTimer();
      }
    });

    return () => {
      subscription.remove();
      if (inactivityTimerRef.current) {
        clearTimeout(inactivityTimerRef.current);
        inactivityTimerRef.current = null;
      }
    };
  }, [authReady, logoutForInactivity, pathname, resetInactivityTimer]);

  const edgeSwipeResponder = useMemo(
    () =>
      PanResponder.create({
        onStartShouldSetPanResponder: () => false,
        onMoveShouldSetPanResponder: (_, gestureState) => {
          if (!canGoHome) return false;
          const horizontalMove = Math.abs(gestureState.dx);
          const verticalMove = Math.abs(gestureState.dy);
          return gestureState.dx > 10 && horizontalMove > verticalMove * 1.15;
        },
        onMoveShouldSetPanResponderCapture: (_, gestureState) => {
          if (!canGoHome) return false;
          const horizontalMove = Math.abs(gestureState.dx);
          const verticalMove = Math.abs(gestureState.dy);
          return gestureState.dx > 10 && horizontalMove > verticalMove * 1.15;
        },
        onPanResponderTerminationRequest: () => false,
        onPanResponderRelease: (_, gestureState) => {
          if (gestureState.dx > 46 || gestureState.vx > 0.35) {
            goBackTarget();
          }
        },
      }),
    [canGoHome, pathname, returnRoute, routeMode]
  );

  return (
    <View
      style={styles.shell}
      onStartShouldSetResponderCapture={() => {
        resetInactivityTimer();
        return false;
      }}
    >
      {!authReady ? (
        <View style={styles.loadingScreen}>
          <ActivityIndicator size="large" color="#5523D2" />
        </View>
      ) : (
        <>
          {showAppHeader ? (
            <View style={styles.appHeader}>
              <Pressable style={styles.headerIconButton} onPress={() => setDrawerOpen(true)}>
                <Ionicons name="menu-outline" size={25} color="#5523D2" />
              </Pressable>
              <View style={styles.headerBrand}>
                <Text style={styles.headerTitle}>IIE Pulse</Text>
              </View>
              <Pressable style={styles.headerIconButton} onPress={() => router.push("/announcement" as any)}>
                <Ionicons name="notifications-outline" size={23} color="#5523D2" />
              </Pressable>
            </View>
          ) : null}
          <Tabs
            screenOptions={{
              headerShown: false,
              tabBarStyle: { display: "none" },
            }}
          >
            <Tabs.Screen name="index" />
            <Tabs.Screen name="loginform" />
            <Tabs.Screen name="walkthrough" />
            <Tabs.Screen name="register" />
            <Tabs.Screen name="dashboard" />
            <Tabs.Screen name="welcome" />
            <Tabs.Screen name="public-overview" />
            <Tabs.Screen name="home" />
            <Tabs.Screen name="attendance/index" />
            <Tabs.Screen name="announcement" />
            <Tabs.Screen name="login-rating-history" />
            <Tabs.Screen name="leaveapply" />
            <Tabs.Screen name="leavehistory" />
            <Tabs.Screen name="logsheet" />
            <Tabs.Screen name="studentdesk" />
            <Tabs.Screen name="materials" />
            <Tabs.Screen name="material-viewer" />
            <Tabs.Screen name="zip-viewer" />
            <Tabs.Screen name="library" />
            <Tabs.Screen name="feestatus" />
            <Tabs.Screen name="profile" />
            <Tabs.Screen name="quizzes" />
            <Tabs.Screen name="app" />
            <Tabs.Screen name="challenge" />
            <Tabs.Screen name="support" />
          </Tabs>
        </>
      )}

      {drawerOpen && showAppHeader ? (
        <View style={styles.drawerLayer}>
          <Pressable style={styles.drawerOverlay} onPress={() => setDrawerOpen(false)} />
          <View style={styles.drawer}>
            <View style={styles.drawerHeader}>
              <View style={styles.drawerBrand}>
                <Pressable
                  style={styles.drawerLogoMark}
                  onPress={() => {
                    setDrawerOpen(false);
                    router.push("/profile" as any);
                  }}
                >
                  <Ionicons name="person-circle-outline" size={48} color="#5523D2" />
                </Pressable>
                <View>
                <Text style={styles.drawerTitle}>IIE Pulse</Text>
                <Text style={styles.drawerSubtitle}>Student Portal</Text>
                </View>
              </View>
              <Pressable style={styles.drawerClose} onPress={() => setDrawerOpen(false)}>
                <Ionicons name="close" size={22} color="#FFFFFF" />
              </Pressable>
            </View>
            <ScrollView contentContainerStyle={styles.drawerList} showsVerticalScrollIndicator={false}>
              {drawerItems.filter(item => showPracticeSkillset || item.module !== "practice").map((item) => {
                const active = item.route ? pathname === item.route : false;
                return (
                  <Pressable
                    key={item.key}
                    style={[styles.drawerItem, active && styles.drawerItemActive]}
                    onPress={() => openDrawerItem(item)}
                  >
                    <Ionicons name={item.icon} size={21} color={active ? "#5523D2" : "#FFFFFF"} />
                    <Text style={[styles.drawerItemText, active && styles.drawerItemTextActive]}>{item.label}{item.key === "daily-activity" && activityUnread && <Text accessibilityLabel="New challenges" style={{color:"#37885b"}}> ●</Text>}</Text>
                  </Pressable>
                );
              })}
            </ScrollView>
          </View>
        </View>
      ) : null}

      {showEdgeSwipeZone ? (
        <View
          {...edgeSwipeResponder.panHandlers}
          pointerEvents="box-only"
          style={styles.edgeSwipeZone}
        />
      ) : null}

      <Modal visible={feedbackVisible} transparent animationType="fade" onRequestClose={markFeedbackPromptSeen}>
        <View style={styles.feedbackOverlay}>
          <View style={styles.feedbackCard}>
            <View style={styles.feedbackIcon}>
              <Ionicons name="chatbubbles-outline" size={28} color="#5523D2" />
            </View>
            <Text style={styles.feedbackTitle}>Student Feedback</Text>
            <Text style={styles.feedbackText}>Please share your feedback about your learning experience.</Text>
            <View style={styles.feedbackActions}>
              <Pressable style={styles.feedbackSecondaryButton} onPress={markFeedbackPromptSeen}>
                <Text style={styles.feedbackSecondaryText}>Later</Text>
              </Pressable>
              <Pressable style={styles.feedbackPrimaryButton} onPress={openFeedbackForm}>
                <Text style={styles.feedbackPrimaryText}>Open Form</Text>
              </Pressable>
            </View>
          </View>
        </View>
      </Modal>
    </View>
  );
}

const styles = StyleSheet.create({
  shell: {
    flex: 1,
  },
  loadingScreen: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#F8F7FF",
  },
  feedbackOverlay: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    padding: 24,
    backgroundColor: "rgba(15, 10, 30, 0.55)",
  },
  feedbackCard: {
    width: "100%",
    maxWidth: 360,
    alignItems: "center",
    padding: 22,
    borderRadius: 24,
    borderWidth: 1,
    borderColor: "#EDE9FE",
    backgroundColor: "#FFFFFF",
  },
  feedbackIcon: {
    width: 58,
    height: 58,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: 14,
    borderRadius: 18,
    backgroundColor: "#F5F3FF",
  },
  feedbackTitle: {
    marginBottom: 8,
    color: "#1F1335",
    fontSize: 20,
    fontWeight: "800",
  },
  feedbackText: {
    marginBottom: 20,
    color: "#5B526E",
    fontSize: 14,
    lineHeight: 21,
    textAlign: "center",
  },
  feedbackActions: {
    alignSelf: "stretch",
    flexDirection: "row",
    gap: 10,
  },
  feedbackSecondaryButton: {
    flex: 1,
    height: 46,
    alignItems: "center",
    justifyContent: "center",
    borderRadius: 14,
    borderWidth: 1,
    borderColor: "#DED7FF",
    backgroundColor: "#FFFFFF",
  },
  feedbackSecondaryText: {
    color: "#5523D2",
    fontWeight: "700",
  },
  feedbackPrimaryButton: {
    flex: 1,
    height: 46,
    alignItems: "center",
    justifyContent: "center",
    borderRadius: 14,
    backgroundColor: "#5523D2",
  },
  feedbackPrimaryText: {
    color: "#FFFFFF",
    fontWeight: "800",
  },
  appHeader: {
    height: 64,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: 16,
    backgroundColor: "#FFFFFF",
    borderBottomWidth: 1,
    borderBottomColor: "#EEE7FF",
  },
  headerIconButton: {
    width: 42,
    height: 42,
    borderRadius: 14,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#F5F3FF",
  },
  headerBrand: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
  },
  headerTitle: {
    color: "#1F1335",
    fontSize: 18,
    fontWeight: "800",
  },
  drawerLayer: {
    ...StyleSheet.absoluteFillObject,
    zIndex: 1200,
    elevation: 1200,
  },
  drawerOverlay: {
    ...StyleSheet.absoluteFillObject,
    backgroundColor: "rgba(15, 23, 42, 0.36)",
  },
  drawer: {
    width: 286,
    height: "100%",
    backgroundColor: "#5523D2",
    paddingTop: 22,
    paddingHorizontal: 16,
  },
  drawerHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingBottom: 18,
    borderBottomWidth: 1,
    borderBottomColor: "rgba(255,255,255,0.16)",
  },
  drawerBrand: {
    flex: 1,
    minWidth: 0,
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
  },
  drawerLogoMark: {
    width: 72,
    height: 72,
    borderRadius: 16,
    backgroundColor: "#FFFFFF",
    alignItems: "center",
    justifyContent: "center",
    overflow: "hidden",
  },
  drawerTitle: {
    color: "#FFFFFF",
    fontSize: 20,
    fontWeight: "800",
  },
  drawerSubtitle: {
    color: "#DDD6FE",
    fontSize: 12,
    marginTop: 2,
  },
  drawerClose: {
    width: 38,
    height: 38,
    borderRadius: 13,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "rgba(255,255,255,0.12)",
  },
  drawerList: {
    paddingVertical: 16,
    gap: 8,
  },
  drawerItem: {
    minHeight: 48,
    borderRadius: 15,
    paddingHorizontal: 14,
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    backgroundColor: "rgba(255,255,255,0.10)",
  },
  drawerItemActive: {
    backgroundColor: "#FFFFFF",
  },
  drawerItemText: {
    color: "#FFFFFF",
    fontSize: 15,
    fontWeight: "700",
  },
  drawerItemTextActive: {
    color: "#5523D2",
  },
  edgeSwipeZone: {
    position: "absolute",
    left: 0,
    top: 64,
    bottom: 0,
    width: 56,
    zIndex: 999,
    elevation: 999,
  },
});
import { showPracticeSkillset } from "@/constants/features";
