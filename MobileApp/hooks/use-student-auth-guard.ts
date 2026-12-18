import AsyncStorage from "@react-native-async-storage/async-storage";
import { usePathname, useRouter } from "expo-router";
import { useEffect, useState } from "react";
import { AppState } from "react-native";
import { refreshPublicStudentSession } from "@/services/api";

const PUBLIC_PATHS = new Set([
  "/",
  "/loginform",
  "/walkthrough",
  "/register",
  "/dashboard",
  "/welcome",
  "/public-overview",
  "/app",
]);

export function useStudentAuthGuard() {
  const router = useRouter();
  const pathname = usePathname();
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let cancelled = false;

    const verify = async () => {
      const promoted = await refreshPublicStudentSession();
      if (cancelled) return;
      if (promoted) router.replace("/home" as any);
      if (PUBLIC_PATHS.has(pathname)) {
        if (!cancelled) setReady(true);
        return;
      }

      const token = await AsyncStorage.getItem("access_token");
      if (!token) {
        router.replace("/loginform" as any);
        return;
      }

      if (!cancelled) setReady(true);
    };

    verify();
    const timer = setInterval(verify, 30000);
    const subscription = AppState.addEventListener("change", state => {
      if (state === "active") verify();
    });
    return () => {
      cancelled = true;
      clearInterval(timer);
      subscription.remove();
    };
  }, [pathname, router]);

  return ready;
}
