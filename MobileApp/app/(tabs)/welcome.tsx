import { ThemedText } from "@/components/themed-text";
import { ThemedView } from "@/components/themed-view";
import {
  AwardItem,
  CalendarEvent,
  CourseOffer,
  GalleryItem,
  NewsItem,
  VlogItem,
  getPublicHomeContent,
  resolveMediaUrl,
  submitReferral,
} from "@/services/api";
import api, { API_BASE_URL, getApiErrorMessage } from "@/services/api";
import axios from "axios";
import { unregisterPublicPushNotifications, unregisterStudentPushNotifications } from "@/services/pushNotifications";
import { practiceTimeLeft } from "@/services/practiceLimit";
import { SkillsetEnergyGauge } from "@/components/skillset-energy-gauge";
import AsyncStorage from "@react-native-async-storage/async-storage";
import { Ionicons } from "@expo/vector-icons";
import { Picker } from "@react-native-picker/picker";
import { ResizeMode, Video } from "expo-av";
import { Href, useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  Animated,
  BackHandler,
  Easing,
  Image,
  Linking,
  PanResponder,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  TextInput,
  useColorScheme,
  View,
} from "react-native";

type ModuleKey =
  | "home"
  | "gallery"
  | "awards"
  | "practice"
  | "calendar"
  | "eventDetail"
  | "announcement"
  | "news"
  | "newsDetail"
  | "referral"
  | "contact"
  | "about";

type WeeklyLoginRating = {
  week_start: string;
  week_end: string;
  stars: number;
  max_stars: number;
  days: {
    date: string;
    day: string;
    login_count: number;
    earned: boolean;
  }[];
};

type BirthdayWish = {
  is_birthday?: boolean;
  student_name?: string;
  message?: string;
  date?: string;
};

type CertificateNotice = { id: number; course_name: string };

const sideNavItems: Array<{
  key: string;
  label: string;
  icon: keyof typeof Ionicons.glyphMap;
  module?: ModuleKey;
  route?: Href;
  privateOnly?: boolean;
}> = [
  { key: "overview", label: "Overview", icon: "grid-outline", route: "/home" },
  { key: "student-desk", label: "Student Desk", icon: "desktop-outline", route: "/studentdesk", privateOnly: true },
  { key: "daily-activity", label: "Daily Activity", icon: "flash-outline", route: "/challenge", privateOnly: true },
  { key: "tests", label: "Tests", icon: "school-outline", route: "/quizzes", privateOnly: true },
  { key: "practice", label: "Practice Your Skillset", icon: "clipboard-outline", module: "practice" },
  { key: "calendar", label: "Calendar", icon: "calendar-outline", module: "calendar" },
  { key: "announcement", label: "Announcements", icon: "megaphone-outline", module: "announcement", privateOnly: true },
  { key: "materials", label: "Materials", icon: "book-outline", route: "/(tabs)/materials", privateOnly: true },
  { key: "reports", label: "Reports", icon: "document-text-outline", route: "/course-documents?mode=reports", privateOnly: true },
  { key: "certificates", label: "Certificates", icon: "ribbon-outline", route: "/course-documents?mode=certificates", privateOnly: true },
  { key: "fee-status", label: "Fee Status", icon: "cash-outline", route: "/feestatus", privateOnly: true },
  { key: "support", label: "Support", icon: "help-buoy-outline", route: "/support", privateOnly: true },
  { key: "gallery", label: "Gallery", icon: "image-outline", module: "gallery" },
  { key: "awards", label: "Awards", icon: "trophy-outline", module: "awards" },
  { key: "news", label: "News", icon: "newspaper-outline", module: "news" },
  { key: "referral", label: "Referral", icon: "person-add-outline", module: "referral" },
  { key: "contact", label: "Contact Us", icon: "business-outline", module: "contact" },
];

const bottomNavItems: Array<{
  key: string;
  label: string;
  icon: keyof typeof Ionicons.glyphMap;
  module?: ModuleKey;
  route?: Href;
  privateOnly?: boolean;
}> = [
  { key: "overview", label: "Overview", icon: "grid-outline", route: "/home" },
  { key: "news", label: "News", icon: "newspaper-outline", module: "news" },
  { key: "home", label: "Home", icon: "home", module: "home" },
  { key: "gallery", label: "Gallery", icon: "image-outline", module: "gallery" },
  { key: "skillset", label: "Skillset", icon: "clipboard-outline", module: "practice" },
];


type AnnouncementSource = "admin" | "counselor" | "trainer";

type AnnouncementItem = {
  id: number | string;
  title: string;
  message: string;
  announcement_type?: string;
  recipient_type?: string;
  created_at?: string;
  created_by_name?: string;
  source?: AnnouncementSource;
  source_label?: string;
  audience_label?: string;
};
type CourseCategory =
  | "Cloud & DevOps"
  | "Networking"
  | "Cybersecurity"
  | "Data & AI"
  | "Programming"
  | "Office & Accounts"
  | "Design"
  | "Testing"
  | "Foundation"
  | "Marketing";

type CourseItem = {
  name: string;
  category: CourseCategory;
  link: string;
};

const courseItems: CourseItem[] = [
  { name: "Artificial Intelligence (AI)", category: "Data & AI", link: "https://indrainstitute.com/courses/ai/" },
  { name: "Python with DS & ML", category: "Data & AI", link: "https://indrainstitute.com/courses/python-with-ds-ml/" },
  { name: "Full Stack Python", category: "Programming", link: "https://indrainstitute.com/courses/full-stack-python/" },
  { name: "Core Python", category: "Programming", link: "https://indrainstitute.com/courses/core-python-2/" },
  { name: "Full Stack Java", category: "Programming", link: "https://indrainstitute.com/courses/full-stack-java/" },
  { name: "Core Java", category: "Programming", link: "https://indrainstitute.com/courses/core-java/" },
  { name: "MERN Stack", category: "Programming", link: "https://indrainstitute.com/courses/mern-stack/" },
  { name: "MERN Stack with AWS", category: "Cloud & DevOps", link: "https://indrainstitute.com/courses/mern-stack-with-aws/" },
  { name: "Java Cloud Architect", category: "Cloud & DevOps", link: "https://indrainstitute.com/?p=763&post_type=courses" },
  { name: "Data Analytics", category: "Data & AI", link: "https://indrainstitute.com/courses/data-analytics/" },
  { name: "Data Scientist Master Programme", category: "Data & AI", link: "https://indrainstitute.com/courses/data-scientist-master-programme/" },
  { name: "Business Analytics", category: "Data & AI", link: "https://indrainstitute.com/courses/business-analytics/" },
  { name: "Flutter", category: "Programming", link: "https://indrainstitute.com/courses/flutter/" },
  { name: "UI/UX", category: "Design", link: "https://indrainstitute.com/courses/ui-ux/" },
  { name: "Web Development", category: "Programming", link: "https://indrainstitute.com/courses/web-development/" },
  { name: "AWS", category: "Cloud & DevOps", link: "https://indrainstitute.com/courses/aws/" },
  { name: "Azure AZ-900", category: "Cloud & DevOps", link: "https://indrainstitute.com/courses/azure-az-900/" },
  { name: "Azure AZ-104", category: "Cloud & DevOps", link: "https://indrainstitute.com/courses/azure-az-104/" },
  { name: "DevOps", category: "Cloud & DevOps", link: "https://indrainstitute.com/courses/devops/" },
  { name: "RHCSA", category: "Cloud & DevOps", link: "https://indrainstitute.com/courses/rhcsa/" },
  { name: "RHCE", category: "Cloud & DevOps", link: "https://indrainstitute.com/courses/rhce/" },
  { name: "Windows AZ-800", category: "Cloud & DevOps", link: "https://indrainstitute.com/courses/windows-az-800/" },
  { name: "Windows AZ-801", category: "Cloud & DevOps", link: "https://indrainstitute.com/courses/windows-az-801/" },
  { name: "A+ N+", category: "Networking", link: "https://indrainstitute.com/courses/a-n/" },
  { name: "CCNA", category: "Networking", link: "https://indrainstitute.com/courses/ccna/" },
  { name: "CCNP", category: "Networking", link: "https://indrainstitute.com/courses/ccnp/" },
  { name: "CCIE", category: "Networking", link: "https://indrainstitute.com/courses/ccie/" },
  { name: "CEH (Certified Ethical Hacking)", category: "Cybersecurity", link: "https://indrainstitute.com/courses/certified-ethical-hacking/" },
  { name: "eJPT", category: "Cybersecurity", link: "https://indrainstitute.com/courses/ejpt/" },
  { name: "HWR", category: "Foundation", link: "https://indrainstitute.com/courses/hwr/" },
  { name: "Security+", category: "Cybersecurity", link: "https://indrainstitute.com/courses/security/" },
  { name: "Automation Testing", category: "Testing", link: "https://indrainstitute.com/courses/automation-testing/" },
  { name: "Selenium with Java", category: "Testing", link: "https://indrainstitute.com/courses/selenium-with-java/" },
  { name: "Advanced Excel", category: "Office & Accounts", link: "https://indrainstitute.com/courses/advance-excel/" },
  { name: "Digital Marketing", category: "Marketing", link: "https://indrainstitute.com/courses/digital-marketing/" },
  { name: "SNE + Cloud", category: "Networking", link: "https://indrainstitute.com/courses/sne-cloud/" },
  { name: "SNE + Cloud & CEH", category: "Cybersecurity", link: "https://indrainstitute.com/courses/sne-cloud-ceh/" },
  { name: "SNE + Cloud & DevOps", category: "Cloud & DevOps", link: "https://indrainstitute.com/courses/sne-cloud-devops/" },
  { name: "AWS & DevOps", category: "Cloud & DevOps", link: "https://indrainstitute.com/courses/aws-devops/" },
  { name: "RHCE + AWS", category: "Cloud & DevOps", link: "https://indrainstitute.com/courses/rhceamazon-web-service/" },
];

const referralBranches = [
  "100ft",
  "Hopes",
  "Kuniyamuthur",
];

const instagramUrl = "https://www.instagram.com/iie_indra_institute?igsh=MXB1OW03N3QyNmV2ag==";
const websiteUrl = "https://indrainstitute.com/";
const facebookUrl = "https://www.facebook.com/share/1B52k1NCH7/";
const youtubeUrl = "https://youtube.com/@learnwithiie?si=BMpOBSpsaclE7ILw";
const googleFormUrl = "https://forms.gle/nKXHiEnnZHZeegig7";
const appLogoLight = require("../../assets/images/icon.png");
const heroStudentsImage = require("../../assets/images/hero-students.png");

const prideSlides: Array<{
  id?: number;
  courseOffer?: boolean;
  kicker: string;
  title: string;
  highlight?: string;
  subtitle: string;
  detail?: string;
  icon: keyof typeof Ionicons.glyphMap;
  color: string;
  softColor: string;
  showJoin?: boolean;
  showHeroImage?: boolean;
  showSocial?: boolean;
}> = [
  {
    kicker: "IIE Pulse",
    title: "Welcome",
    highlight: "IIE",
    subtitle: "Your success starts here.",
    icon: "school-outline",
    color: "#5523D2",
    softColor: "#EEE7FF",
    showJoin: true,
    showHeroImage: true,
  },
  {
    kicker: "IIE Prouds",
    title: "Our Social Links",
    subtitle: "Stay connected with IIE",
    icon: "share-social-outline",
    color: "#16A34A",
    softColor: "#DCFCE7",
    showSocial: true,
  },
  {
    kicker: "IIE Prouds",
    title: "ISO Certified",
    subtitle: "Quality You Can Trust",
    detail: "ISO 9001:2015 Certified",
    icon: "ribbon-outline",
    color: "#0EA5E9",
    softColor: "#E0F2FE",
  },
  {
    kicker: "IIE Prouds",
    title: "60K+",
    subtitle: "Learners",
    detail: "Learn • Grow • Win",
    icon: "people-outline",
    color: "#F59E0B",
    softColor: "#FEF3C7",
  },
  {
    kicker: "IIE Prouds",
    title: "Our Vision",
    subtitle: "Building Skills for a Better Future",
    detail: "Learn • Grow • Succeed",
    icon: "rocket-outline",
    color: "#EC4899",
    softColor: "#FCE7F3",
  },
];

const contactLocations = [
  {
    name: "Head Office",
    branch: "Coimbatore",
    address: "65/1 S.S complex 2, 7th street, Tatabad, 100ft road, Near BEA, Coimbatore - 641012",
    phone: "+919159779111",
    mapUrl: "https://maps.app.goo.gl/hVou5sSBtXymttwA8?g_st=aw",
  },
  {
    name: "Hopes Branch",
    branch: "Coimbatore",
    address: "GR complex 1st floor, 1567 Avinashi Road, Hopes, Coimbatore - 641004",
    phone: "+918124119111",
    mapUrl: "https://maps.app.goo.gl/39gjrBTiZiXNG3r2A?g_st=aw",
  },
  {
    name: "Kuniyamuthur Branch",
    branch: "Coimbatore",
    address: "First Floor, AAKIFAA Complex, Palghat Main Road, Opposite to Muthoot Finance, Coimbatore - 641008",
    phone: "+919626779111",
    mapUrl: "https://maps.app.goo.gl/BcE2Ahmd9q2y6cXH8?g_st=aw",
  },
];

function openExternalLink(url: string) {
  if (url) {
    Linking.openURL(url);
    return;
  }

  Alert.alert("Link not added", "Please share this link to enable the button.");
}

function openPhone(phone: string) {
  Linking.openURL(`tel:${phone.replace(/\D/g, "")}`);
}

function openMap(mapUrl: string) {
  Linking.openURL(mapUrl);
}

export default function WelcomeScreen() {
  const router = useRouter();
  const { module, itemId, mediaType } = useLocalSearchParams<{ module?: string; itemId?: string; mediaType?: string }>();
  const appLogo = appLogoLight;
  const slideAnim = useRef(new Animated.Value(1)).current;
  const starAnim = useRef(new Animated.Value(0)).current;
  const [activeModule, setActiveModule] = useState<ModuleKey>("home");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [gallery, setGallery] = useState<GalleryItem[]>([]);
  const [awards, setAwards] = useState<AwardItem[]>([]);
  const [vlogs, setVlogs] = useState<VlogItem[]>([]);
  const [news, setNews] = useState<NewsItem[]>([]);
  const [calendarEvents, setCalendarEvents] = useState<CalendarEvent[]>([]);
  const [courseOffers, setCourseOffers] = useState<CourseOffer[]>([]);
  const [selectedEvent, setSelectedEvent] = useState<CalendarEvent | null>(null);
  const [selectedNews, setSelectedNews] = useState<NewsItem | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [activeNewsIndex, setActiveNewsIndex] = useState(0);
  const [isPrivateUser, setIsPrivateUser] = useState(false);
  const [loginRating, setLoginRating] = useState<WeeklyLoginRating | null>(null);
  const [birthdayWish, setBirthdayWish] = useState<BirthdayWish | null>(null);
  const [isJoiningDay, setIsJoiningDay] = useState(false);
  const [studentFirstName, setStudentFirstName] = useState("Student");
  const [learnerKey, setLearnerKey] = useState("");
  const [issuedCertificate, setIssuedCertificate] = useState<CertificateNotice | null>(null);
  const [drawerProfilePhoto, setDrawerProfilePhoto] = useState("");
  const drawerSwipeResponder = useMemo(
    () =>
      PanResponder.create({
        onMoveShouldSetPanResponder: (event, gesture) =>
          !drawerOpen &&
          isPrivateUser &&
          event.nativeEvent.pageX <= 28 &&
          gesture.dx > 24 &&
          Math.abs(gesture.dy) < 24,
        onPanResponderRelease: (_event, gesture) => {
          if (gesture.dx > 42 && isPrivateUser) {
            setDrawerOpen(true);
          }
        },
      }),
    [drawerOpen, isPrivateUser]
  );

  useEffect(() => {
    loadSession();
    loadContent();
  }, []);

  useEffect(() => {
    const requestedModule = Array.isArray(module) ? module[0] : module;
    const allowedModules: ModuleKey[] = ["home", "gallery", "awards", "practice", "calendar", "announcement", "news", "referral", "contact", "about"];
    if (!showPracticeSkillset && requestedModule === "practice") { setActiveModule("home"); return; }
    if (requestedModule && allowedModules.includes(requestedModule as ModuleKey)) {
      setActiveModule(requestedModule as ModuleKey);
    }
  }, [module]);

  useEffect(() => {
    if (module !== "calendar" || !itemId || loading) return;
    const event = calendarEvents.find(item => item.id === Number(itemId));
    if (event) {
      setSelectedEvent(event);
      setActiveModule("eventDetail");
    }
  }, [module, itemId, loading, calendarEvents]);

  useFocusEffect(
    useCallback(() => {
      setDrawerOpen(false);
      loadSession();
    }, [])
  );

  useFocusEffect(useCallback(() => {
    if (activeModule !== "home") return;
    let active = true;
    const refreshOffers = async () => {
      try {
        const response = await api.get("course-offers/", { params: { _: Date.now() } });
        if (active) setCourseOffers(Array.isArray(response.data?.results) ? response.data.results : Array.isArray(response.data) ? response.data : []);
      } catch { if (active) setCourseOffers([]); }
    };
    refreshOffers();
    const timer = setInterval(refreshOffers, 10000);
    return () => { active = false; clearInterval(timer); };
  }, [activeModule]));

  useEffect(() => {
    setDrawerOpen(false);
  }, [isPrivateUser]);

  useEffect(() => {
    if (!news.length) {
      setActiveNewsIndex(0);
      return;
    }

    setActiveNewsIndex((index) => (index >= news.length ? 0 : index));

    if (news.length === 1) {
      return;
    }

    const timer = setInterval(() => {
      setActiveNewsIndex((index) => (index + 1) % news.length);
    }, 3200);

    return () => clearInterval(timer);
  }, [news.length]);

  useEffect(() => {
    slideAnim.setValue(0);
    Animated.timing(slideAnim, {
      toValue: 1,
      duration: 520,
      easing: Easing.out(Easing.cubic),
      useNativeDriver: true,
    }).start();
  }, [activeNewsIndex, slideAnim]);

  useEffect(() => {
    Animated.spring(starAnim, {
      toValue: loginRating?.stars || 0,
      friction: 6,
      tension: 70,
      useNativeDriver: true,
    }).start();
  }, [loginRating?.stars, starAnim]);

  useEffect(() => {
    const subscription = BackHandler.addEventListener("hardwareBackPress", () => {
      if (drawerOpen) {
        setDrawerOpen(false);
        return true;
      }

      if (activeModule === "newsDetail") {
        setActiveModule("news");
        return true;
      }

      if (activeModule === "eventDetail") {
        setActiveModule("calendar");
        return true;
      }

      if (activeModule !== "home") {
        setActiveModule("home");
        router.replace("/welcome" as any);
        return true;
      }

      router.replace("/dashboard" as any);
      return true;
    });

    return () => subscription.remove();
  }, [activeModule, drawerOpen]);

  const slideStyle = useMemo(
    () => ({
      opacity: slideAnim.interpolate({
        inputRange: [0, 1],
        outputRange: [0.35, 1],
      }),
      transform: [
        {
          translateX: slideAnim.interpolate({
            inputRange: [0, 1],
            outputRange: [90, 0],
          }),
        },
      ],
    }),
    [slideAnim]
  );

  const moveNews = (direction: "next" | "prev") => {
    if (!news.length) return;
    setActiveNewsIndex((index) => {
      if (direction === "next") return (index + 1) % news.length;
      return (index - 1 + news.length) % news.length;
    });
  };

  const loadContent = async () => {
    setErrorMsg("");
    const result = await getPublicHomeContent();

    if (result.success) {
      setGallery(result.data.gallery);
      setAwards(result.data.awards || []);
      setVlogs(result.data.vlogs);
      setNews(result.data.news);
      setCalendarEvents(result.data.calendarEvents || []);
      setCourseOffers(result.data.courseOffers || []);
      setErrorMsg("");
    } else {
      setGallery([]);
      setAwards([]);
      setVlogs([]);
      setNews([]);
      setCalendarEvents([]);
      setCourseOffers([]);
      setErrorMsg("");
    }

    setLoading(false);
    setRefreshing(false);
  };

  const handleRefresh = async () => {
    setRefreshing(true);
    await loadSession();
    await loadContent();
  };

  const loadSession = async () => {
    const token = await AsyncStorage.getItem("access_token");
    const studentPk = token ? await AsyncStorage.getItem("student_pk") : null;
    const guestRaw = token ? null : await AsyncStorage.getItem("guest_session");
    let guestUsername = "";
    try { guestUsername = guestRaw ? String(JSON.parse(guestRaw)?.username || "") : ""; } catch { guestUsername = ""; }
    setLearnerKey(token ? `student:${studentPk || token}` : `public:${guestUsername}`);
    setIsPrivateUser(!!token);
    if (!token) {
      setLoginRating(null);
      setBirthdayWish(null);
      setIsJoiningDay(false);
      setIssuedCertificate(null);
      setDrawerProfilePhoto("");
      return;
    }

    try {
      const [ratingResponse, dashboardResponse, profileResponse, certificateResponse] = await Promise.allSettled([
        api.get("/student/login-rating/"),
        api.get("/dashboard/student/"),
        api.get("/students/me/"),
        api.get("/student/certificates/"),
      ]);
      setLoginRating(ratingResponse.status === "fulfilled" ? ratingResponse.value.data?.current_week || null : null);
      if (dashboardResponse.status === "fulfilled") {
        setBirthdayWish(dashboardResponse.value.data?.birthday_wish || null);
        setIsJoiningDay(Boolean(dashboardResponse.value.data?.is_joining_day));
        setStudentFirstName(dashboardResponse.value.data?.student?.first_name || "Student");
      }
      if (profileResponse.status === "fulfilled") {
        const photo = profileResponse.value.data?.photo;
        setDrawerProfilePhoto(photo ? resolveMediaUrl(photo, String(api.defaults.baseURL || "")) : "");
      }
      if (certificateResponse.status === "fulfilled") {
        const certificates: CertificateNotice[] = certificateResponse.value.data?.results || [];
        setIssuedCertificate(certificates[0] || null);
      }
    } catch {
      // Keep the last dashboard state when a transient request fails.
    }
  };

  const showRegisterPrompt = () => {
    setDrawerOpen(false);
    Alert.alert(
      "Access restricted",
      "This feature is available for enrolled students. Kindly contact our counsellor at 9159779111 to join with IIE Pulse.",
      [
        { text: "Cancel", style: "cancel" },
        { text: "Register", onPress: () => openExternalLink(googleFormUrl) },
      ]
    );
  };

  const openModule = (module: ModuleKey) => {
    setActiveModule(module);
    setDrawerOpen(false);
  };

  const openNavItem = (item: (typeof sideNavItems)[number] | (typeof bottomNavItems)[number]) => {
    if (item.key === "overview") {
      setDrawerOpen(false);
      router.replace((isPrivateUser ? "/home" : "/public-overview") as any);
      return;
    }

    if (item.privateOnly && !isPrivateUser) {
      showRegisterPrompt();
      return;
    }

    if (item.route) {
      setDrawerOpen(false);
      router.replace(item.route as any);
      return;
    }

    if (item.module) {
      openModule(item.module);
    }
  };

  const openEventDetail = (event: CalendarEvent) => {
    setSelectedEvent(event);
    setActiveModule("eventDetail");
    setDrawerOpen(false);
  };

  const openNewsDetail = (item: NewsItem) => {
    setSelectedNews(item);
    setActiveModule("newsDetail");
    setDrawerOpen(false);
  };

  const handleLogout = async () => {
    try {
      const token = await AsyncStorage.getItem("access_token");
      const refresh = await AsyncStorage.getItem("refresh_token");
      if (token) {
        await unregisterStudentPushNotifications();
        await api.post("auth/logout/", { refresh });
      } else {
        const guestRaw = await AsyncStorage.getItem("guest_session");
        const guest = guestRaw ? JSON.parse(guestRaw) : null;
        if (guest?.username) {
          if (guest.public_session) await unregisterPublicPushNotifications(guest.public_session);
          await api.post("public-users/logout/", { username: guest.username });
        }
      }
    } catch {
      // Keep local logout responsive even if the network request fails.
    }

    await AsyncStorage.multiRemove([
      "guest_session",
      "access_token",
      "refresh_token",
      "student_id",
      "student_pk",
      "student_name",
      "session_paused",
    ]);
    setIsPrivateUser(false);
    setLearnerKey("");
    setActiveModule("home");
    router.replace("/loginform" as any);
  };

  return (
    <ThemedView style={styles.container} {...drawerSwipeResponder.panHandlers}>
      {drawerOpen ? (
        <>
          <Pressable style={styles.drawerOverlay} onPress={() => setDrawerOpen(false)} />
          <View style={styles.drawer}>
            <View style={styles.drawerHeader}>
              <Pressable
                style={styles.logoMarkSmall}
                onPress={() => {
                  if (!isPrivateUser) return;
                  setDrawerOpen(false);
                  router.push("/profile" as any);
                }}
              >
                {drawerProfilePhoto ? (
                  <Image source={{ uri: drawerProfilePhoto }} style={styles.drawerProfileImage} resizeMode="cover" />
                ) : (
                  <Ionicons name="person-circle-outline" size={56} color="#5523D2" />
                )}
              </Pressable>
              <View>
                <ThemedText style={styles.drawerTitle}>IIE Pulse</ThemedText>
                <ThemedText style={styles.drawerSubtitle}>
                  {isPrivateUser ? "Student access" : "Learning access"}
                </ThemedText>
              </View>
            </View>

            <ScrollView
              style={styles.drawerScroll}
              showsVerticalScrollIndicator={false}
              contentContainerStyle={styles.drawerList}
            >
              {sideNavItems.filter(item => showPracticeSkillset || item.module !== "practice").map((item) => (
                (() => {
                  const active = item.module === activeModule;
                  return (
                    <Pressable
                      key={item.key}
                      style={[
                        styles.drawerItem,
                        active && styles.drawerItemActive,
                      ]}
                      onPress={() => openNavItem(item)}
                    >
                      <Ionicons
                        name={item.icon}
                        size={21}
                        color={active ? "#5523D2" : "#EDE9FE"}
                      />
                      <ThemedText
                        style={[
                          styles.drawerItemText,
                          active && styles.drawerItemTextActive,
                        ]}
                      >
                        {item.label}
                      </ThemedText>
                    </Pressable>
                  );
                })()
              ))}
            </ScrollView>

            <Pressable style={styles.logoutItem} onPress={handleLogout}>
              <Ionicons name="log-out-outline" size={21} color="#FEE2E2" />
              <ThemedText style={styles.logoutText}>Logout</ThemedText>
            </Pressable>
          </View>
        </>
      ) : null}

      <ScrollView
        showsVerticalScrollIndicator={false}
        contentContainerStyle={styles.scrollContent}
        refreshControl={
          <RefreshControl refreshing={refreshing} onRefresh={handleRefresh} />
        }
      >
        <View style={styles.header}>
          <Pressable style={styles.menuButton} onPress={() => setDrawerOpen(true)}>
            <Ionicons name="menu-outline" size={28} color="#5523D2" />
          </Pressable>

          <View style={styles.brandRow}>
            {activeModule === "home" ? (
              <View style={styles.logoMark}>
                <Image source={appLogo} style={styles.logoImage} resizeMode="contain" />
              </View>
            ) : (
              <ThemedText style={styles.headerTextLogo}>IIE Pulse</ThemedText>
            )}
          </View>

          {isPrivateUser ? (
            <WelcomeWeeklyRating
              rating={loginRating}
              animatedValue={starAnim}
              onPress={() => router.push("/login-rating-history" as any)}
            />
          ) : (
            <Pressable style={styles.notificationButton} onPress={showRegisterPrompt}>
              <Ionicons name="star-outline" size={22} color="#5523D2" />
            </Pressable>
          )}
        </View>

        {errorMsg ? <ThemedText style={styles.errorText}>{errorMsg}</ThemedText> : null}

        {activeModule === "home" ? (
          <HomeContent
            key={learnerKey}
            learnerKey={learnerKey}
            news={news}
            newsError={errorMsg}
            activeNewsIndex={activeNewsIndex}
            slideStyle={slideStyle}
            moveNews={moveNews}
            openModule={openModule}
            openEventDetail={openEventDetail}
            calendarEvents={calendarEvents}
            courseOffers={courseOffers}
            birthdayWish={birthdayWish}
            isJoiningDay={isJoiningDay}
            studentFirstName={studentFirstName}
            issuedCertificate={issuedCertificate}
          />
        ) : activeModule === "gallery" ? (
          <GalleryModule loading={loading} gallery={gallery} vlogs={vlogs} targetId={itemId} mediaType={mediaType} />
        ) : activeModule === "awards" ? (
          <AwardsModule loading={loading} awards={awards} targetId={itemId} />
        ) : activeModule === "news" ? (
          <NewsModule loading={loading} news={news} openNewsDetail={openNewsDetail} />
        ) : activeModule === "newsDetail" && selectedNews ? (
          <NewsDetailModule item={selectedNews} />
        ) : activeModule === "practice" ? (
          <PracticeModule />
        ) : activeModule === "announcement" ? (
          <AnnouncementModule />
        ) : activeModule === "calendar" ? (
          <CalendarModule loading={loading} events={calendarEvents} openEventDetail={openEventDetail} />
        ) : activeModule === "eventDetail" && selectedEvent ? (
          <EventDetailModule event={selectedEvent} onBack={() => setActiveModule("home")} />
        ) : activeModule === "referral" ? (
          <ReferralModule />
        ) : activeModule === "contact" ? (
          <ContactModule />
        ) : (
          <PlaceholderModule module={activeModule} />
        )}
      </ScrollView>

      <View style={styles.commonBottomNav}>
        {bottomNavItems.filter(item => showPracticeSkillset || item.module !== "practice").map((item) => {
          const active =
            (item.module && activeModule === item.module) ||
            (item.key === "overview" && false);
          return (
            <Pressable
              key={item.key}
              style={[styles.bottomNavItem, active && styles.bottomNavItemActive]}
              onPress={() => openNavItem(item)}
            >
              <Ionicons
                name={item.icon}
                size={21}
                color={active ? "#FFFFFF" : "#E9D5FF"}
              />
              <ThemedText style={[styles.bottomNavText, active && styles.bottomNavTextActive]}>
                {item.label}
              </ThemedText>
            </Pressable>
          );
        })}
      </View>
    </ThemedView>
  );
}

function WelcomeWeeklyRating({
  rating,
  animatedValue,
  onPress,
}: {
  rating: WeeklyLoginRating | null;
  animatedValue: Animated.Value;
  onPress: () => void;
}) {
  const stars = rating?.stars ?? 0;
  const scale = animatedValue.interpolate({
    inputRange: [0, 5],
    outputRange: [0.96, 1.04],
    extrapolate: "clamp",
  });

  return (
    <Pressable style={styles.weeklyRatingCard} onPress={onPress}>
      <Animated.View style={[styles.weeklyStarsRow, { transform: [{ scale }] }]}>
        {Array.from({ length: 5 }).map((_, index) => (
          <Ionicons
            key={index}
            name={index < stars ? "star" : "star-outline"}
            size={13}
            color={index < stars ? "#F59E0B" : "#D8CFF6"}
          />
        ))}
      </Animated.View>
      <ThemedText style={styles.weeklyRatingScore}>{stars}/5</ThemedText>
    </Pressable>
  );
}

function HomeContent({
  learnerKey,
  news,
  newsError,
  activeNewsIndex,
  slideStyle,
  moveNews,
  openModule,
  openEventDetail,
  calendarEvents,
  courseOffers,
  birthdayWish,
  isJoiningDay,
  studentFirstName,
  issuedCertificate,
}: {
  learnerKey: string;
  news: NewsItem[];
  newsError: string;
  activeNewsIndex: number;
  slideStyle: object;
  moveNews: (direction: "next" | "prev") => void;
  openModule: (module: ModuleKey) => void;
  openEventDetail: (event: CalendarEvent) => void;
  calendarEvents: CalendarEvent[];
  courseOffers: CourseOffer[];
  birthdayWish: BirthdayWish | null;
  isJoiningDay: boolean;
  studentFirstName: string;
  issuedCertificate: CertificateNotice | null;
}) {
  const router = useRouter();
  const colorScheme = useColorScheme();
  const isDarkTheme = colorScheme === "dark";
  const headline = news[activeNewsIndex] || news[0];
  const upcomingEvents = calendarEvents
    .filter((event) => event.event_date >= new Date().toISOString().slice(0, 10))
    .sort((a, b) => `${a.event_date}T${a.event_time}`.localeCompare(`${b.event_date}T${b.event_time}`));
  const eventScrollRef = useRef<ScrollView>(null);
  const [eventIndex, setEventIndex] = useState(0);
  const [showAllCourses, setShowAllCourses] = useState(false);
  const courseReveal = useRef(new Animated.Value(0)).current;
  const heroSlideAnim = useRef(new Animated.Value(1)).current;
  const certificateEntrance = useRef(new Animated.Value(0)).current;
  const [heroSlideIndex, setHeroSlideIndex] = useState(0);
  const [heroSlideHeld, setHeroSlideHeld] = useState(false);
  const [interestedOfferIds, setInterestedOfferIds] = useState<number[]>([]);
  const [interestPending, setInterestPending] = useState(false);
  const offerIdsKey = courseOffers.map(offer => offer.id).join(",");
  useEffect(() => {
    setInterestedOfferIds([]);
    if (!offerIdsKey || !learnerKey || learnerKey === "public:") return;
    let active = true;
    const load = async () => {
      const guest = JSON.parse(await AsyncStorage.getItem("guest_session") || "null");
      const response = await api.get("course-offers/interests/", { params: { ...(guest?.public_session ? { public_session: guest.public_session } : {}), _: Date.now() } });
      if (active) setInterestedOfferIds(response.data.offer_ids || []);
    };
    load().catch(() => {});
    return () => { active = false; };
  }, [offerIdsKey, learnerKey]);
  const expressOfferInterest = async (offerId: number) => {
    if (interestPending || interestedOfferIds.includes(offerId)) return;
    setInterestPending(true);
    try {
      const guest = JSON.parse(await AsyncStorage.getItem("guest_session") || "null");
      await api.post(`course-offers/${offerId}/interest/`, guest?.public_session ? { public_session: guest.public_session } : {});
      setInterestedOfferIds(ids => [...ids, offerId]);
      Alert.alert("Interest sent", "Thank you! Our counselor will contact you soon.");
    } catch (error) {
      Alert.alert("Could not send interest", getApiErrorMessage(error, "Please try again."));
    } finally { setInterestPending(false); }
  };
  useEffect(() => {
    if (!issuedCertificate) return;
    certificateEntrance.setValue(0);
    Animated.timing(certificateEntrance, { toValue: 1, duration: 650, easing: Easing.out(Easing.back(1.2)), useNativeDriver: true }).start();
  }, [issuedCertificate?.id]);
  const visibleCourses = showAllCourses ? courseItems : courseItems.slice(0, 4);
  const offerSlides: typeof prideSlides = courseOffers.map((offer, index) => ({
    id: offer.id, courseOffer: true, kicker: "Course Offer", title: offer.course_name,
    subtitle: offer.description, icon: "school-outline" as const,
    color: ["#0EA5E9", "#16A34A", "#F59E0B", "#EC4899"][index % 4],
    softColor: ["#E0F2FE", "#DCFCE7", "#FEF3C7", "#FCE7F3"][index % 4],
  }));
  const heroSlides = [...prideSlides.slice(0, 2), ...(offerSlides.length ? offerSlides : prideSlides.slice(2))];
  const activeHeroSlide = heroSlides[heroSlideIndex] || heroSlides[0];
  const heroSlideMotion = {
    opacity: heroSlideAnim,
    transform: [
      {
        scale: heroSlideAnim.interpolate({
          inputRange: [0, 1],
          outputRange: [0.97, 1],
        }),
      },
    ],
  };

  useEffect(() => {
    if (upcomingEvents.length <= 1) return;
    const timer = setInterval(() => {
      setEventIndex((current) => {
        const next = (current + 1) % upcomingEvents.length;
        eventScrollRef.current?.scrollTo({ x: next * 264, animated: true });
        return next;
      });
    }, 3600);
    return () => clearInterval(timer);
  }, [upcomingEvents.length]);

  useEffect(() => {
    courseReveal.setValue(0);
    Animated.timing(courseReveal, {
      toValue: 1,
      duration: 520,
      easing: Easing.out(Easing.cubic),
      useNativeDriver: true,
    }).start();
  }, [courseReveal, showAllCourses]);

  useEffect(() => {
    setHeroSlideIndex(0);
  }, [heroSlides.length]);

  useEffect(() => {
    if (heroSlideHeld || heroSlides.length <= 1) return;
    const timer = setInterval(() => {
      heroSlideAnim.stopAnimation();
      heroSlideAnim.setValue(0);
      setHeroSlideIndex((current) => (current + 1) % heroSlides.length);
    }, 5000);

    return () => {
      clearInterval(timer);
      heroSlideAnim.stopAnimation();
    };
  }, [heroSlideAnim, heroSlides.length, heroSlideHeld]);

  useEffect(() => {
    const entrance = Animated.timing(heroSlideAnim, {
      toValue: 1,
      duration: 480,
      easing: Easing.out(Easing.cubic),
      useNativeDriver: true,
    });
    entrance.start();
    return () => entrance.stop();
  }, [heroSlideAnim, heroSlideIndex]);

  return (
    <>
      {issuedCertificate ? (
        <Animated.View style={[styles.hero, styles.milestoneHero, { opacity: certificateEntrance, transform: [{ scale: certificateEntrance.interpolate({ inputRange: [0, 1], outputRange: [0.94, 1] }) }] }]}>
          <View style={styles.milestoneKicker}><Ionicons name="ribbon-outline" size={15} color="#86EFAC" /><ThemedText style={styles.milestoneKickerText}>CERTIFICATE ISSUED</ThemedText></View>
          <Ionicons name="ribbon" size={42} color="#86EFAC" style={styles.milestoneIcon} />
          <ThemedText style={styles.milestoneTitle}>Congratulations, {studentFirstName}!</ThemedText>
          <ThemedText style={styles.milestoneCopy}>Your {issuedCertificate.course_name} certificate is ready. We wish you every success in your career ahead.</ThemedText>
          <Pressable style={styles.milestoneButton} onPress={() => router.push("/course-documents?mode=certificates" as any)} accessibilityRole="button">
            <ThemedText style={styles.milestoneButtonText}>View certificate</ThemedText>
            <Ionicons name="arrow-forward" size={18} color="#FFFFFF" />
          </Pressable>
        </Animated.View>
      ) : isJoiningDay ? (
        <View style={[styles.hero, styles.milestoneHero]}>
          <View style={styles.milestoneKicker}><Ionicons name="school-outline" size={15} color="#86EFAC" /><ThemedText style={styles.milestoneKickerText}>YOUR FIRST DAY</ThemedText></View>
          <ThemedText style={styles.milestoneTitle}>Welcome to IIE, {studentFirstName}!</ThemedText>
          <ThemedText style={styles.milestoneCopy}>We are delighted to have you with us. Please keep these course completion requirements in mind:</ThemedText>
          <View style={styles.milestoneRules}>
            <ThemedText style={styles.milestoneRule}>Maintain at least 90% attendance.</ThemedText>
            <ThemedText style={styles.milestoneRule}>Complete at least seven tests and seven quizzes, meeting the required passing score for each.</ThemedText>
            <ThemedText style={styles.milestoneRule}>Pay your course fees in full by the applicable due dates.</ThemedText>
            <ThemedText style={styles.milestoneRule}>Confirm every session after your trainer marks it complete.</ThemedText>
          </View>
        </View>
      ) : birthdayWish?.is_birthday ? (
        <WelcomeBirthdayHero studentName={birthdayWish.student_name || "Student"} />
      ) : (
      <View style={[styles.hero, isDarkTheme && styles.heroDark]} onTouchStart={() => setHeroSlideHeld(true)} onTouchEnd={() => setHeroSlideHeld(false)} onTouchCancel={() => setHeroSlideHeld(false)}>
        <Animated.View style={[styles.heroSlide, heroSlideMotion]}>
        {activeHeroSlide.courseOffer ? (
          <View style={styles.heroOfferSlide}>
            <View style={styles.heroOfferTop}><View style={[styles.heroKickerPill, { backgroundColor: activeHeroSlide.softColor }]}><Ionicons name="school-outline" size={13} color={activeHeroSlide.color} /><ThemedText style={[styles.heroKickerText, { color: activeHeroSlide.color }]}>COURSE OFFER</ThemedText></View><Image source={require("../../assets/images/iie-offer-logo.png")} style={styles.heroOfferLogo} resizeMode="contain" /></View>
            <ThemedText style={styles.heroOfferTitle} numberOfLines={2} adjustsFontSizeToFit minimumFontScale={0.8}>{activeHeroSlide.title}</ThemedText>
            <ThemedText style={styles.heroOfferDescription} numberOfLines={4} adjustsFontSizeToFit minimumFontScale={0.85}>{activeHeroSlide.subtitle}</ThemedText>
            <View style={[styles.heroOfferLine, { backgroundColor: activeHeroSlide.color }]} />
            <Pressable onPress={() => expressOfferInterest(activeHeroSlide.id!)} disabled={interestPending || interestedOfferIds.includes(activeHeroSlide.id!)} style={[styles.heroOfferInterest, (interestPending || interestedOfferIds.includes(activeHeroSlide.id!)) && styles.heroOfferInterestDisabled]}><ThemedText style={styles.heroOfferInterestText}>{interestedOfferIds.includes(activeHeroSlide.id!) ? "Interested" : interestPending ? "Sending..." : "I'm Interested"}</ThemedText></Pressable>
          </View>
        ) : activeHeroSlide.showSocial ? (
          <View style={styles.heroSocialSlide}>
            <ThemedText style={styles.heroSocialTitle}>Our Social Links</ThemedText>
            <ThemedText style={styles.heroSocialSubtitle}>Stay connected with IIE</ThemedText>
            <View style={styles.heroSocialGrid}>
              {([
                { name: "logo-facebook", label: "Facebook", url: facebookUrl, color: "#77AAFF" },
                { name: "logo-instagram", label: "Instagram", url: instagramUrl, color: "#EA4D9B" },
                { name: "logo-youtube", label: "YouTube", url: youtubeUrl, color: "#FF7B73" },
                { name: "globe-outline", label: "Website", url: websiteUrl, color: "#62CDB8" },
              ] as const).map(link => (
                <Pressable key={link.label} accessibilityRole="link" accessibilityLabel={`Visit IIE on ${link.label}`} onPress={() => openExternalLink(link.url)} style={styles.heroSocialLink}>
                  <Ionicons name={link.name} size={27} color={link.color} />
                  <ThemedText style={styles.heroSocialLabel}>{link.label}</ThemedText>
                </Pressable>
              ))}
            </View>
          </View>
        ) : (<>
        <View style={[styles.heroCopy, !activeHeroSlide.showJoin && styles.heroCopyProud]}>
          <View style={[styles.heroKickerPill, { backgroundColor: activeHeroSlide.softColor }]}>
            <Ionicons name={activeHeroSlide.icon} size={13} color={activeHeroSlide.color} />
            <ThemedText style={[styles.heroKickerText, { color: activeHeroSlide.color }]}>
              {activeHeroSlide.kicker}
            </ThemedText>
          </View>
          <ThemedText style={[styles.heroTitle, isDarkTheme && styles.heroTitleDark]}>
            {activeHeroSlide.title}
            {activeHeroSlide.highlight ? (
              <>
                {" "}
                <ThemedText style={[styles.heroHighlight, isDarkTheme && styles.heroHighlightDark]}>
                  {activeHeroSlide.highlight}
                </ThemedText>
              </>
            ) : null}
          </ThemedText>
          <ThemedText
            style={[
              styles.heroSubtitle,
              isDarkTheme && styles.heroSubtitleDark,
              !activeHeroSlide.showJoin && styles.heroSubtitleProud,
            ]}
          >
            {activeHeroSlide.subtitle}
          </ThemedText>
          {activeHeroSlide.detail ? (
            <ThemedText style={[styles.heroDetail, { color: activeHeroSlide.color }]}>
              {activeHeroSlide.detail}
            </ThemedText>
          ) : null}
          <View style={styles.heroLines}>
            <View style={[styles.heroLineLong, { backgroundColor: activeHeroSlide.color }]} />
            <View style={[styles.heroLineShort, { backgroundColor: activeHeroSlide.color }]} />
          </View>
          {activeHeroSlide.showJoin ? (
            <Pressable style={styles.joinButton} onPress={() => openExternalLink(googleFormUrl)}>
              <ThemedText style={styles.joinText}>Join Us</ThemedText>
              <View style={styles.joinArrow}>
                <Ionicons name="arrow-forward" size={22} color="#5523D2" />
              </View>
            </Pressable>
          ) : (
            <View style={[styles.proudBadge, { backgroundColor: activeHeroSlide.color }]}>
              <ThemedText style={styles.proudBadgeText}>IIE Proud</ThemedText>
            </View>
          )}
        </View>

        <View style={[styles.heroArt, !activeHeroSlide.showJoin && styles.heroArtProud]}>
          {activeHeroSlide.showHeroImage ? (
            <Image
              source={heroStudentsImage}
              style={styles.heroStudentsImage}
              resizeMode="contain"
            />
          ) : (
            <View style={[styles.proudArtCard, { backgroundColor: activeHeroSlide.softColor }]}>
              <View style={[styles.proudArtHalo, { borderColor: activeHeroSlide.color }]} />
              <View style={[styles.proudArtIcon, { backgroundColor: activeHeroSlide.color }]}>
                <Ionicons name={activeHeroSlide.icon} size={34} color="#FFFFFF" />
              </View>
              <View style={styles.proudDollRow}>
                <View style={[styles.proudDoll, { backgroundColor: activeHeroSlide.color }]} />
                <View style={[styles.proudDoll, styles.proudDollSmall, { backgroundColor: activeHeroSlide.color }]} />
              </View>
            </View>
          )}
        </View>

        </>)}

        </Animated.View>
      </View>
      )}

      <View style={styles.flashNews}>
          <View style={styles.flashTopRow}>
            <View style={styles.flashBadge}>
              <Ionicons name="flash" size={16} color="#fff" />
              <ThemedText style={styles.flashBadgeText}>LATEST NEWS</ThemedText>
            </View>
            <ThemedText style={styles.carouselCount}>
              {news.length ? `${activeNewsIndex + 1} / ${news.length}` : "0 / 0"}
            </ThemedText>
          </View>

          <View style={styles.carouselBody}>
            <Pressable
              style={styles.carouselControl}
              onPress={() => moveNews("prev")}
              disabled={news.length <= 1}
            >
              <Ionicons name="chevron-back" size={21} color="#5523D2" />
            </Pressable>

            <Pressable style={styles.carouselSlide} onPress={() => openModule("news")}>
            <Animated.View style={[styles.flashCopy, slideStyle]}>
              <ThemedText style={styles.flashTitle} numberOfLines={1}>
                {headline?.title || (newsError ? "News not loaded" : "No news posted yet")}
              </ThemedText>
              <ThemedText style={styles.flashText} numberOfLines={2}>
                {headline?.message ||
                  newsError ||
                  "Latest technology news will appear here."}
              </ThemedText>
            </Animated.View>
            </Pressable>

            <Pressable
              style={styles.carouselControl}
              onPress={() => moveNews("next")}
              disabled={news.length <= 1}
            >
              <Ionicons name="chevron-forward" size={21} color="#5523D2" />
            </Pressable>
          </View>

        </View>

      <View style={styles.courseSection}>
        <View style={styles.courseHeading}>
          <View style={styles.courseHeadingIcon}>
            <Ionicons name="school-outline" size={20} color="#5523D2" />
          </View>
          <ThemedText style={styles.courseHeadingTitle}>Course Catalog</ThemedText>
        </View>

        <View style={styles.courseGrid}>
          {visibleCourses.map((course, index) => {
            const visual = getCourseVisual(course.category);
            const animatedStyle = {
              opacity: courseReveal,
              transform: [
                {
                  translateY: courseReveal.interpolate({
                    inputRange: [0, 1],
                    outputRange: [14 + index * 2, 0],
                  }),
                },
              ],
            };

            return (
              <Animated.View
                key={`${course.name}-${course.category}`}
                style={[styles.courseCard, animatedStyle]}
              >
                <View style={styles.courseCardContent}>
                  <View style={[styles.courseIconTile, { backgroundColor: visual.softColor }]}>
                    <Ionicons name={visual.icon} size={29} color={visual.color} />
                  </View>

                  <View style={styles.courseCopy}>
                    <ThemedText
                      style={styles.courseTitle}
                      numberOfLines={3}
                      adjustsFontSizeToFit
                      minimumFontScale={0.78}
                    >
                      {course.name}
                    </ThemedText>

                    <View style={styles.courseMetaRow}>
                      <View style={[styles.courseMetaDot, { backgroundColor: visual.color }]} />
                      <ThemedText style={styles.courseMetaText} numberOfLines={1}>
                        {course.category}
                      </ThemedText>
                    </View>
                  </View>
                </View>

                <Pressable
                  accessibilityLabel={`View ${course.name} course`}
                  style={[styles.courseArrowButton, { backgroundColor: visual.color }]}
                  onPress={() => openExternalLink(course.link)}
                >
                  <Ionicons name="arrow-forward" size={16} color="#FFFFFF" />
                </Pressable>

                <View style={[styles.courseBottomLine, { backgroundColor: visual.color }]} />
              </Animated.View>
            );
          })}
        </View>

        <Pressable style={styles.courseToggle} onPress={() => setShowAllCourses((value) => !value)}>
          <ThemedText style={styles.courseToggleText}>
            {showAllCourses ? "Show less" : "See more courses"}
          </ThemedText>
          <Ionicons
            name={showAllCourses ? "chevron-up" : "chevron-down"}
            size={18}
            color="#5523D2"
          />
        </Pressable>
      </View>

      <View style={styles.homeCalendarCard}>
        <View style={styles.homeCalendarHeader}>
          <View>
            <ThemedText style={styles.homeCalendarKicker}>Highlights</ThemedText>
            <ThemedText style={styles.homeCalendarTitle}>Upcoming Events</ThemedText>
          </View>
          <Pressable style={styles.homeCalendarButton} onPress={() => openModule("calendar")}>
            <Ionicons name="calendar-outline" size={18} color="#FFFFFF" />
          </Pressable>
        </View>
        <ScrollView
          ref={eventScrollRef}
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={styles.eventCarousel}
          snapToInterval={264}
          decelerationRate="fast"
        >
          {upcomingEvents.length ? upcomingEvents.map((event, index) => {
            const active = index === eventIndex;
            return (
            <Pressable key={event.id} style={[styles.eventSlide, active && styles.eventSlideActive]} onPress={() => openEventDetail(event)}>
              <View style={[styles.eventDatePill, active && styles.eventDatePillActive]}>
                <ThemedText style={styles.eventDateDay}>{formatDay(event.event_date)}</ThemedText>
                <ThemedText style={styles.eventDateMonth}>{formatMonth(event.event_date)}</ThemedText>
              </View>
              <View style={styles.eventSlideCopy}>
                <ThemedText style={styles.eventSlideTitle} numberOfLines={1}>{event.event_name}</ThemedText>
                <ThemedText style={styles.eventSlideTime}>{formatEventTime(event.event_time)}</ThemedText>
                <ThemedText style={styles.eventSlideMessage} numberOfLines={2}>{event.message}</ThemedText>
              </View>
            </Pressable>
            );
          }) : (
            <View style={styles.eventSlideEmpty}>
              <ThemedText style={styles.eventSlideTitle}>No events posted yet</ThemedText>
              <ThemedText style={styles.eventSlideMessage}>Admin calendar events will appear here.</ThemedText>
            </View>
          )}
        </ScrollView>
      </View>

      <View style={styles.connectedBanner}>
        <View style={styles.bannerIcon}>
          <Ionicons name="notifications" size={28} color="#5523D2" />
        </View>
        <View style={styles.bannerCopy}>
          <ThemedText style={styles.bannerTitle}>IIE Spotlight</ThemedText>
          <ThemedText style={styles.bannerText}>
            A glimpse into IIE. Discover what's new.
          </ThemedText>
          <View style={styles.socialLinks}>
            <Pressable
              style={styles.socialButton}
              onPress={() => openExternalLink(instagramUrl)}
            >
              <Ionicons name="logo-instagram" size={18} color="#5523D2" />
            </Pressable>
            <Pressable
              style={styles.socialButton}
              onPress={() => openExternalLink(websiteUrl)}
            >
              <Ionicons name="globe-outline" size={18} color="#5523D2" />
            </Pressable>
            <Pressable
              style={styles.socialButton}
              onPress={() => openExternalLink(facebookUrl)}
            >
              <Ionicons name="logo-facebook" size={18} color="#5523D2" />
            </Pressable>
            <Pressable
              style={styles.socialButton}
              onPress={() => openExternalLink(youtubeUrl)}
            >
              <Ionicons name="logo-youtube" size={18} color="#5523D2" />
            </Pressable>
          </View>
        </View>
      </View>
    </>
  );
}

function WelcomeBirthdayHero({ studentName }: { studentName: string }) {
  const floatAnim = useRef(new Animated.Value(0)).current;
  const sparkleAnim = useRef(new Animated.Value(0)).current;
  const confettiAnim = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    const floatLoop = Animated.loop(
      Animated.sequence([
        Animated.timing(floatAnim, {
          toValue: 1,
          duration: 1800,
          easing: Easing.inOut(Easing.sin),
          useNativeDriver: true,
        }),
        Animated.timing(floatAnim, {
          toValue: 0,
          duration: 1800,
          easing: Easing.inOut(Easing.sin),
          useNativeDriver: true,
        }),
      ])
    );
    const sparkleLoop = Animated.loop(
      Animated.timing(sparkleAnim, {
        toValue: 1,
        duration: 2400,
        easing: Easing.linear,
        useNativeDriver: true,
      })
    );
    const confettiLoop = Animated.loop(
      Animated.timing(confettiAnim, {
        toValue: 1,
        duration: 1900,
        easing: Easing.out(Easing.cubic),
        useNativeDriver: true,
      })
    );
    floatLoop.start();
    sparkleLoop.start();
    confettiLoop.start();
    return () => {
      floatLoop.stop();
      sparkleLoop.stop();
      confettiLoop.stop();
    };
  }, [confettiAnim, floatAnim, sparkleAnim]);

  const lift = floatAnim.interpolate({
    inputRange: [0, 1],
    outputRange: [0, -12],
  });
  const sparkleSpin = sparkleAnim.interpolate({
    inputRange: [0, 1],
    outputRange: ["0deg", "360deg"],
  });
  const burstScale = confettiAnim.interpolate({
    inputRange: [0, 0.18, 1],
    outputRange: [0.3, 1, 4.8],
  });
  const burstOpacity = confettiAnim.interpolate({
    inputRange: [0, 0.18, 1],
    outputRange: [0, 1, 0],
  });
  const sprinkleDrop = confettiAnim.interpolate({
    inputRange: [0, 1],
    outputRange: [-18, 118],
  });
  const sprinkleOpacity = confettiAnim.interpolate({
    inputRange: [0, 0.25, 0.85, 1],
    outputRange: [0, 1, 1, 0],
  });

  return (
    <View style={styles.welcomeBirthdayHero}>
      <Animated.View
        style={[
          styles.welcomeBirthdayBurst,
          { opacity: burstOpacity, transform: [{ scale: burstScale }] },
        ]}
      />
      {[
        ["12%", "#FDE68A", 0],
        ["28%", "#2EC4B6", 35],
        ["45%", "#FFFFFF", -18],
        ["62%", "#F97316", 22],
        ["79%", "#E84855", -32],
        ["90%", "#C4B5FD", 14],
      ].map(([left, color, rotate], index) => (
        <Animated.View
          key={`${left}-${index}`}
          style={[
            styles.welcomeBirthdaySprinkle,
            {
              left: left as any,
              backgroundColor: color as string,
              opacity: sprinkleOpacity,
              transform: [
                { translateY: sprinkleDrop },
                { rotate: `${rotate}deg` },
              ],
            },
          ]}
        />
      ))}
      <Animated.Text
        style={[
          styles.welcomeBirthdayBalloon,
          styles.welcomeBirthdayBalloonOne,
          { transform: [{ translateY: lift }, { rotate: "-5deg" }] },
        ]}
      >
        🎈
      </Animated.Text>
      <Animated.Text
        style={[
          styles.welcomeBirthdayBalloon,
          styles.welcomeBirthdayBalloonTwo,
          { transform: [{ translateY: lift }, { rotate: "7deg" }] },
        ]}
      >
        🎉
      </Animated.Text>
      <Animated.View
        style={[
          styles.welcomeBirthdaySparkle,
          { transform: [{ rotate: sparkleSpin }] },
        ]}
      >
        <Ionicons name="sparkles-outline" size={26} color="#FDE68A" />
      </Animated.View>
      <View style={styles.welcomeBirthdayCopy}>
        <ThemedText style={styles.welcomeBirthdayKicker}>Birthday Celebration</ThemedText>
        <ThemedText style={styles.welcomeBirthdayTitle}>Happy Birthday</ThemedText>
        <ThemedText style={styles.welcomeBirthdayName} numberOfLines={2}>{studentName}!</ThemedText>
        <ThemedText style={styles.welcomeBirthdayText}>
          Wishing you success, confidence, and a year full of bright learning moments.
        </ThemedText>
      </View>
      <Animated.Text style={[styles.welcomeBirthdayCake, { transform: [{ translateY: lift }] }]}>
        🎂
      </Animated.Text>
    </View>
  );
}

function GalleryModule({
  loading,
  gallery,
  vlogs,
  targetId,
  mediaType,
}: {
  loading: boolean;
  gallery: GalleryItem[];
  vlogs: VlogItem[];
  targetId?: string;
  mediaType?: string;
}) {
  const [activeTab, setActiveTab] = useState<"photos" | "videos">("photos");
  const [openFolder, setOpenFolder] = useState<string | null>(null);
  useEffect(() => {
    if (!targetId || loading) return;
    const isVideo = mediaType === "video";
    const item = (isVideo ? vlogs : gallery).find(entry => entry.id === Number(targetId));
    if (item) {
      setActiveTab(isVideo ? "videos" : "photos");
      const folders = isVideo ? groupMediaFolders(vlogs, "video") : groupMediaFolders(gallery, "image");
      setOpenFolder(folders.find(folder => folder.items.some(entry => entry.id === item.id))?.name || null);
    }
  }, [targetId, mediaType, loading, gallery, vlogs]);
  if (loading) return <LoadingRow />;

  const photoFolders = groupMediaFolders(gallery, "image");
  const videoFolders = groupMediaFolders(vlogs, "video");
  const activeFolders = activeTab === "photos" ? photoFolders : videoFolders;
  const activeCount = activeTab === "photos" ? gallery.length : vlogs.length;
  const selectedFolder = activeFolders.find((folder) => folder.name === openFolder) || null;
  const selectedItems = selectedFolder ? [...selectedFolder.items].sort((a, b) => Number(b.id === Number(targetId)) - Number(a.id === Number(targetId))) : [];

  return (
    <ModulePanel title="Gallery" icon="image-outline">
      <View style={styles.mediaTabs}>
        {[
          { key: "photos", label: "Photos", count: gallery.length, icon: "image-outline" },
          { key: "videos", label: "Videos", count: vlogs.length, icon: "videocam-outline" },
        ].map((tab) => {
          const selected = activeTab === tab.key;
          return (
            <Pressable
              key={tab.key}
              style={[styles.mediaTab, selected && styles.mediaTabActive]}
              onPress={() => {
                setActiveTab(tab.key as "photos" | "videos");
                setOpenFolder(null);
              }}
            >
              <Ionicons name={tab.icon as keyof typeof Ionicons.glyphMap} size={16} color={selected ? "#FFFFFF" : "#5523D2"} />
              <ThemedText style={[styles.mediaTabText, selected && styles.mediaTabTextActive]}>
                {tab.label} ({tab.count})
              </ThemedText>
            </Pressable>
          );
        })}
      </View>

      {activeCount && selectedFolder ? (
        <View style={styles.folderCard}>
          <Pressable style={styles.folderBackButton} onPress={() => setOpenFolder(null)}>
            <Ionicons name="arrow-back" size={16} color="#5523D2" />
            <ThemedText style={styles.folderBackText}>Back to folders</ThemedText>
          </Pressable>
          <View style={styles.folderHeader}>
            <View style={styles.folderIcon}>
              <Ionicons name="folder-open-outline" size={18} color="#5523D2" />
            </View>
            <View style={{ flex: 1 }}>
              <ThemedText style={styles.folderTitle} numberOfLines={1}>{selectedFolder.name}</ThemedText>
              <ThemedText style={styles.folderMeta}>{selectedFolder.items.length} {activeTab === "photos" ? "photos" : "videos"}</ThemedText>
            </View>
          </View>

          {activeTab === "photos" ? (
            <View style={styles.galleryGrid}>
              {(selectedItems as GalleryItem[]).map((item) => (
                <Pressable
                  key={item.id}
                  style={[styles.galleryTile, item.id === Number(targetId) && { borderWidth: 2, borderColor: "#BD8025" }]}
                  onPress={() => openMedia(item.image)}
                >
                  <Image source={{ uri: item.image }} style={styles.galleryImage} />
                  <ThemedText style={styles.tileTitle} numberOfLines={1}>
                    {item.title}
                  </ThemedText>
                </Pressable>
              ))}
            </View>
          ) : (
            <View style={styles.videoGrid}>
              {(selectedItems as VlogItem[]).map((item) => (
                <Pressable key={item.id} style={[styles.videoTile, item.id === Number(targetId) && { borderWidth: 2, borderColor: "#BD8025" }]} onPress={() => openMedia(item.video)}>
                  <View style={styles.videoThumb}>
                    <Video
                      source={{ uri: item.video }}
                      style={styles.videoThumbVideo}
                      resizeMode={ResizeMode.COVER}
                      shouldPlay={false}
                      isMuted
                    />
                    <View style={styles.videoThumbShade} />
                    <View style={styles.videoPlayBubble}>
                      <Ionicons name="play" size={18} color="#FFFFFF" />
                    </View>
                  </View>
                  <ThemedText style={styles.videoTileTitle} numberOfLines={2}>
                    {item.title}
                  </ThemedText>
                </Pressable>
              ))}
            </View>
          )}
        </View>
      ) : activeCount ? (
        <View style={styles.folderList}>
          {activeFolders.map((folder) => (
            <Pressable key={`${activeTab}-${folder.name}`} style={styles.folderCard} onPress={() => setOpenFolder(folder.name)}>
              <View style={styles.folderHeader}>
                <View style={styles.folderIcon}>
                  <Ionicons name="folder-open-outline" size={18} color="#5523D2" />
                </View>
                <View style={{ flex: 1 }}>
                  <ThemedText style={styles.folderTitle} numberOfLines={1}>{folder.name}</ThemedText>
                  <ThemedText style={styles.folderMeta}>{folder.items.length} {activeTab === "photos" ? "photos" : "videos"}</ThemedText>
                </View>
                <Ionicons name="chevron-forward" size={20} color="#94A3B8" />
              </View>
              <MediaFolderPreview folder={folder} type={activeTab} />
            </Pressable>
          ))}
        </View>
      ) : (
        <EmptyRow text={`No gallery ${activeTab} posted yet.`} />
      )}
    </ModulePanel>
  );
}

function AwardsModule({
  loading,
  awards,
  targetId,
}: {
  loading: boolean;
  awards: AwardItem[];
  targetId?: string;
}) {
  const [openFolder, setOpenFolder] = useState<string | null>(null);
  useEffect(() => {
    if (!targetId || loading) return;
    setOpenFolder(groupMediaFolders(awards, "image")
      .find(folder => folder.items.some(item => item.id === Number(targetId)))?.name || null);
  }, [targetId, loading, awards]);
  if (loading) return <LoadingRow />;

  const awardFolders = groupMediaFolders(awards, "image");
  const selectedFolder = awardFolders.find((folder) => folder.name === openFolder) || null;
  const selectedItems = selectedFolder ? [...selectedFolder.items].sort((a, b) => Number(b.id === Number(targetId)) - Number(a.id === Number(targetId))) : [];

  return (
    <ModulePanel title="Awards" icon="trophy-outline">
      {selectedFolder ? (
        <View style={styles.folderCard}>
          <Pressable style={styles.folderBackButton} onPress={() => setOpenFolder(null)}>
            <Ionicons name="arrow-back" size={16} color="#5523D2" />
            <ThemedText style={styles.folderBackText}>Back to folders</ThemedText>
          </Pressable>
          <View style={styles.folderHeader}>
            <View style={styles.folderIcon}>
              <Ionicons name="trophy-outline" size={18} color="#5523D2" />
            </View>
            <View style={{ flex: 1 }}>
              <ThemedText style={styles.folderTitle} numberOfLines={1}>{selectedFolder.name}</ThemedText>
              <ThemedText style={styles.folderMeta}>{selectedFolder.items.length} awards</ThemedText>
            </View>
          </View>
          <View style={styles.galleryGrid}>
            {(selectedItems as AwardItem[]).map((item) => (
              <Pressable key={item.id} style={[styles.galleryTile, item.id === Number(targetId) && { borderWidth: 2, borderColor: "#BD8025" }]} onPress={() => openMedia(item.image)}>
                <Image source={{ uri: item.image }} style={styles.galleryImage} />
                <ThemedText style={styles.awardDescriptionHighlight} numberOfLines={4}>
                  {item.description || item.title}
                </ThemedText>
              </Pressable>
            ))}
          </View>
        </View>
      ) : awardFolders.length ? (
        <View style={styles.folderList}>
          {awardFolders.map((folder) => (
            <Pressable key={`awards-${folder.name}`} style={styles.folderCard} onPress={() => setOpenFolder(folder.name)}>
              <View style={styles.folderHeader}>
                <View style={styles.folderIcon}>
                  <Ionicons name="trophy-outline" size={18} color="#5523D2" />
                </View>
                <View style={{ flex: 1 }}>
                  <ThemedText style={styles.folderTitle} numberOfLines={1}>{folder.name}</ThemedText>
                  <ThemedText style={styles.folderMeta}>{folder.items.length} awards</ThemedText>
                </View>
                <Ionicons name="chevron-forward" size={20} color="#94A3B8" />
              </View>
              <MediaFolderPreview folder={folder} type="photos" />
            </Pressable>
          ))}
        </View>
      ) : (
        <EmptyRow text="No awards posted yet." />
      )}
    </ModulePanel>
  );
}

function groupMediaFolders<T extends { folder_name?: string; created_at?: string }>(
  items: T[],
  mediaKey: "image" | "video"
) {
  const grouped = items.reduce<Record<string, T[]>>((acc, item) => {
    const name = (item.folder_name || "General").trim() || "General";
    if (!acc[name]) acc[name] = [];
    acc[name].push(item);
    return acc;
  }, {});

  return Object.entries(grouped).map(([name, folderItems]) => ({
    name,
    items: folderItems.sort((a, b) => new Date(b.created_at || 0).getTime() - new Date(a.created_at || 0).getTime()),
    mediaKey,
  }));
}

function MediaFolderPreview({
  folder,
  type,
}: {
  folder: { name: string; items: (GalleryItem | VlogItem)[] };
  type: "photos" | "videos";
}) {
  const previewItems = folder.items.slice(0, 3);

  return (
    <View style={styles.folderPreviewRow}>
      {previewItems.map((item, index) => (
        <View key={`${type}-${item.id}`} style={[styles.folderPreviewTile, index > 0 && styles.folderPreviewOverlap]}>
          {type === "photos" ? (
            <Image source={{ uri: (item as GalleryItem).image }} style={styles.folderPreviewImage} />
          ) : (
            <View style={styles.folderPreviewVideo}>
              <Ionicons name="play" size={18} color="#FFFFFF" />
            </View>
          )}
        </View>
      ))}
      {folder.items.length > 3 ? (
        <View style={[styles.folderPreviewTile, styles.folderPreviewMore, styles.folderPreviewOverlap]}>
          <ThemedText style={styles.folderPreviewMoreText}>+{folder.items.length - 3}</ThemedText>
        </View>
      ) : null}
    </View>
  );
}

function VlogsModule({ loading, vlogs }: { loading: boolean; vlogs: VlogItem[] }) {
  if (loading) return <LoadingRow />;

  return (
    <ModulePanel title="Vlogs" icon="videocam-outline">
      {vlogs.length ? (
        <View style={styles.vlogList}>
          {vlogs.map((item) => (
            <View key={item.id} style={styles.vlogCard}>
              <View style={styles.vlogVideoWrap}>
                <Video
                  source={{ uri: item.video }}
                  style={styles.vlogVideo}
                  useNativeControls
                  resizeMode={ResizeMode.COVER}
                />
              </View>
              <View style={styles.vlogInfoRow}>
                <View style={styles.vlogPlayBadge}>
                  <Ionicons name="play" size={14} color="#FFFFFF" />
                </View>
                <View style={styles.vlogInfoCopy}>
                  <ThemedText style={styles.vlogTitle} numberOfLines={2}>
                    {item.title}
                  </ThemedText>
                  <ThemedText style={styles.vlogSubtitle}>Tap video to play</ThemedText>
                </View>
                <Pressable style={styles.vlogOpenButton} onPress={() => openMedia(item.video)}>
                  <Ionicons name="open-outline" size={17} color="#5523D2" />
                </Pressable>
              </View>
            </View>
          ))}
        </View>
      ) : (
        <EmptyRow text="No vlogs posted yet." />
      )}
    </ModulePanel>
  );
}

function NewsModule({
  loading,
  news,
  openNewsDetail,
}: {
  loading: boolean;
  news: NewsItem[];
  openNewsDetail: (item: NewsItem) => void;
}) {
  if (loading) return <LoadingRow />;

  const sortedNews = [...news].sort((a, b) =>
    new Date(b.created_at || 0).getTime() - new Date(a.created_at || 0).getTime()
  );

  return (
    <ModulePanel title="News" icon="newspaper-outline">
      {sortedNews.length ? (
        <View style={styles.newsList}>
          <View style={styles.newsSummaryCard}>
            <View style={styles.newsSummaryIcon}>
              <Ionicons name="newspaper" size={22} color="#FFFFFF" />
            </View>
            <View style={styles.newsSummaryCopy}>
              <ThemedText style={styles.newsSummaryTitle}>Latest Updates</ThemedText>
              <ThemedText style={styles.newsSummaryText}>
                {sortedNews.length} live technology update{sortedNews.length === 1 ? "" : "s"}
              </ThemedText>
            </View>
          </View>

          {sortedNews.map((item) => (
            <Pressable
              key={item.id}
              style={styles.newsCard}
              onPress={() => openNewsDetail(item)}
            >
              <View style={styles.newsCardTop}>
                {item.image ? (
                  <Image source={{ uri: item.image }} style={styles.newsImage} />
                ) : (
                  <View style={styles.newsImageFallback}>
                    <Ionicons name="newspaper-outline" size={24} color="#5523D2" />
                  </View>
                )}
                <View style={styles.newsTitleWrap}>
                  <ThemedText style={styles.newsDate}>{formatNewsDate(item.created_at)}</ThemedText>
                  <ThemedText style={styles.newsTitle} numberOfLines={2}>{item.title}</ThemedText>
                </View>
              </View>
              <ThemedText style={styles.newsMessage} numberOfLines={4}>{item.message}</ThemedText>
              <View style={styles.newsActionRow}>
                <ThemedText style={styles.newsActionText}>Read full details</ThemedText>
                <Ionicons name="arrow-forward" size={15} color="#5523D2" />
              </View>
            </Pressable>
          ))}
        </View>
      ) : (
        <EmptyRow text="No technology news available yet." />
      )}
    </ModulePanel>
  );
}

function NewsDetailModule({ item }: { item: NewsItem }) {
  const sourceLabel = item.source || "Google News";
  const articleUrl = item.originalUrl || item.original_url;
  const publishedAt = item.publishedDate || item.published_at || item.created_at;

  return (
    <ModulePanel title="News Details" icon="newspaper-outline">
      <View style={styles.newsDetailCard}>
        <View style={styles.newsDetailHero}>
          {item.image ? (
            <Pressable onPress={() => openMedia(item.image)} style={styles.newsDetailImageWrap}>
              <Image source={{ uri: item.image }} style={styles.newsDetailImage} />
            </Pressable>
          ) : (
            <View style={styles.newsDetailHeroFallback}>
              <Ionicons name="newspaper-outline" size={38} color="#FFFFFF" />
            </View>
          )}
          <View style={styles.newsDetailHeroOverlay}>
            <View style={styles.newsDetailCategoryPill}>
              <Ionicons name="flash-outline" size={13} color="#FFFFFF" />
              <ThemedText style={styles.newsDetailCategoryText}>Technology</ThemedText>
            </View>
          </View>
        </View>

        <View style={styles.newsDetailMetaRow}>
          <View style={styles.newsDetailSourcePill}>
            <Ionicons name="radio-outline" size={14} color="#5523D2" />
            <ThemedText style={styles.newsDetailSource} numberOfLines={1}>{sourceLabel}</ThemedText>
          </View>
          <View style={styles.newsDetailDatePill}>
            <Ionicons name="time-outline" size={14} color="#6B7280" />
            <ThemedText style={styles.newsDetailDate}>{formatNewsDate(publishedAt)}</ThemedText>
          </View>
        </View>

        <ThemedText style={styles.newsDetailTitle}>{item.title}</ThemedText>

        <View style={styles.newsDetailMessageBox}>
          {renderLinkedMessage(item.message, styles.newsDetailMessage, styles.messageLink)}
        </View>

        <View style={styles.newsDetailActionBar}>
          {item.image ? (
            <Pressable style={styles.newsDetailSecondaryAction} onPress={() => openMedia(item.image)}>
              <Ionicons name="image-outline" size={18} color="#5523D2" />
              <ThemedText style={styles.newsDetailSecondaryText}>Image</ThemedText>
            </Pressable>
          ) : null}
          {articleUrl ? (
            <Pressable style={styles.newsDetailPrimaryAction} onPress={() => Linking.openURL(articleUrl)}>
              <ThemedText style={styles.newsDetailPrimaryText}>Read Article</ThemedText>
              <Ionicons name="open-outline" size={18} color="#FFFFFF" />
            </Pressable>
          ) : null}
        </View>
      </View>
    </ModulePanel>
  );
}

function CalendarModule({
  loading,
  events,
  openEventDetail,
}: {
  loading: boolean;
  events: CalendarEvent[];
  openEventDetail: (event: CalendarEvent) => void;
}) {
  const today = new Date();
  const todayKey = toDateKey(today);
  const firstEventDate = useMemo(() => {
    const sorted = [...events].sort((a, b) =>
      `${a.event_date}T${a.event_time}`.localeCompare(`${b.event_date}T${b.event_time}`)
    );
    return (sorted.find((event) => event.event_date >= todayKey) || sorted[0])?.event_date || todayKey;
  }, [events]);
  const [mode, setMode] = useState<"month" | "day">("month");
  const [viewDate, setViewDate] = useState(new Date(today.getFullYear(), today.getMonth(), 1));
  const [selectedDate, setSelectedDate] = useState(todayKey);

  useEffect(() => {
    setSelectedDate((current) => current || todayKey);
    setViewDate(new Date(today.getFullYear(), today.getMonth(), 1));
  }, [events.length, firstEventDate, today.getFullYear(), today.getMonth(), todayKey]);

  const firstDay = new Date(viewDate.getFullYear(), viewDate.getMonth(), 1);
  const lastDay = new Date(viewDate.getFullYear(), viewDate.getMonth() + 1, 0);
  const days: Array<Date | null> = [];
  for (let i = 0; i < firstDay.getDay(); i++) days.push(null);
  for (let day = 1; day <= lastDay.getDate(); day++) {
    days.push(new Date(viewDate.getFullYear(), viewDate.getMonth(), day));
  }
  while (days.length % 7 !== 0) days.push(null);
  const dailyDates = Array.from({ length: lastDay.getDate() }, (_, index) =>
    new Date(viewDate.getFullYear(), viewDate.getMonth(), index + 1)
  );

  const eventsByDate = events.reduce<Record<string, CalendarEvent[]>>((acc, event) => {
    acc[event.event_date] = acc[event.event_date] || [];
    acc[event.event_date].push(event);
    return acc;
  }, {});
  const selectedEvents = [...(eventsByDate[selectedDate] || [])].sort((a, b) =>
    a.event_time.localeCompare(b.event_time)
  );
  const eventDateCount = Object.keys(eventsByDate).length;

  if (loading) return <LoadingRow />;

  const moveMonth = (delta: number) => {
    setViewDate((prev) => new Date(prev.getFullYear(), prev.getMonth() + delta, 1));
  };

  const selectDate = (date: Date) => {
    const key = toDateKey(date);
    setSelectedDate(key);
    setMode("day");
  };

  return (
    <ModulePanel title="Calendar" icon="calendar-outline">
      <View style={styles.calendarShell}>
        <View style={styles.calendarTopbar}>
          <View>
            <ThemedText style={styles.calendarMonth}>
              {viewDate.toLocaleDateString("en-IN", { month: "long", year: "numeric" })}
            </ThemedText>
            <ThemedText style={styles.calendarSub}>
              {events.length} event{events.length === 1 ? "" : "s"} on {eventDateCount} date{eventDateCount === 1 ? "" : "s"}
            </ThemedText>
          </View>
          <View style={styles.calendarActions}>
            <Pressable style={styles.calendarIconButton} onPress={() => moveMonth(-1)}>
              <Ionicons name="chevron-back" size={20} color="#5523D2" />
            </Pressable>
            <Pressable style={styles.calendarIconButton} onPress={() => moveMonth(1)}>
              <Ionicons name="chevron-forward" size={20} color="#5523D2" />
            </Pressable>
          </View>
        </View>

        <View style={styles.segmented}>
          <Pressable
            style={[styles.segment, mode === "month" && styles.segmentActive]}
            onPress={() => setMode("month")}
          >
            <ThemedText style={[styles.segmentText, mode === "month" && styles.segmentTextActive]}>Monthly</ThemedText>
          </Pressable>
          <Pressable
            style={[styles.segment, mode === "day" && styles.segmentActive]}
            onPress={() => setMode("day")}
          >
            <ThemedText style={[styles.segmentText, mode === "day" && styles.segmentTextActive]}>Daily</ThemedText>
          </Pressable>
        </View>

        {mode === "month" ? (
          <>
            <View style={styles.weekRow}>
              {["S", "M", "T", "W", "T", "F", "S"].map((day, index) => (
                <ThemedText key={`${day}-${index}`} style={styles.weekDay}>{day}</ThemedText>
              ))}
            </View>
            <View style={styles.monthGrid}>
              {days.map((date, index) => {
                const key = date ? toDateKey(date) : `blank-${index}`;
                const dayEvents = date ? eventsByDate[key] || [] : [];
                const hasEvents = dayEvents.length > 0;
                const active = key === selectedDate;
                const isToday = key === toDateKey(today);
                return (
                  <Pressable
                    key={key}
                    style={[
                      styles.monthCell,
                      hasEvents && styles.monthCellHasEvent,
                      isToday && styles.monthCellToday,
                      active && !isToday && hasEvents && styles.monthCellActive,
                    ]}
                    disabled={!date}
                    onPress={() => date && selectDate(date)}
                  >
                    {date ? (
                      <>
                        <ThemedText style={[
                          styles.monthCellText,
                          hasEvents && styles.monthCellEventText,
                          isToday && styles.todayCellText,
                          active && !isToday && hasEvents && styles.monthCellTextActive,
                        ]}>
                          {date.getDate()}
                        </ThemedText>
                        {hasEvents ? (
                          <View style={[styles.monthEventCount, active && styles.monthEventCountActive]}>
                            <ThemedText style={[styles.monthEventCountText, active && styles.monthEventCountTextActive]}>
                              {dayEvents.length}
                            </ThemedText>
                          </View>
                        ) : null}
                      </>
                    ) : null}
                  </Pressable>
                );
              })}
            </View>
          </>
        ) : (
          <View style={styles.dayPanel}>
            <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.dayDateRail}>
              {dailyDates.map((date) => {
                const key = toDateKey(date);
                const dayEvents = eventsByDate[key] || [];
                const active = key === selectedDate;
                const isToday = key === todayKey;
                return (
                  <Pressable
                    key={key}
                    style={[styles.dayDateChip, dayEvents.length > 0 && styles.dayDateChipHasEvent, isToday && styles.dayDateChipToday, active && !isToday && styles.dayDateChipActive]}
                    onPress={() => setSelectedDate(key)}
                  >
                    <ThemedText style={[styles.dayDateWeek, (active || isToday) && styles.dayDateTextActive]}>
                      {date.toLocaleDateString("en-IN", { weekday: "short" })}
                    </ThemedText>
                    <ThemedText style={[
                      styles.dayDateNumber,
                      dayEvents.length > 0 && styles.dayDateNumberHasEvent,
                      (active || isToday) && styles.dayDateTextActive,
                    ]}>{date.getDate()}</ThemedText>
                    {dayEvents[0] ? (
                      <ThemedText style={[styles.dayDateEventName, (active || isToday) && styles.dayDateTextActive]} numberOfLines={1}>
                        {dayEvents[0].event_name}
                      </ThemedText>
                    ) : (
                      <ThemedText style={styles.dayDateEmptyName}>No event</ThemedText>
                    )}
                  </Pressable>
                );
              })}
            </ScrollView>
            <ThemedText style={styles.dayPanelTitle}>{formatFullDate(selectedDate)}</ThemedText>
            {selectedEvents.length ? selectedEvents.map((event) => (
              <Pressable key={event.id} style={styles.dayEventCard} onPress={() => openEventDetail(event)}>
                <View style={styles.dayEventTime}>
                  <ThemedText style={styles.dayEventTimeText}>{formatEventTime(event.event_time)}</ThemedText>
                </View>
                <View style={styles.dayEventCopy}>
                  <ThemedText style={styles.dayEventTitle} numberOfLines={1}>{event.event_name}</ThemedText>
                  <ThemedText style={styles.dayEventMessage} numberOfLines={2}>{event.message}</ThemedText>
                </View>
                <Ionicons name="chevron-forward" size={18} color="#98A2B3" />
              </Pressable>
            )) : (
              <EmptyRow text="No events for this day." />
            )}
          </View>
        )}
      </View>
    </ModulePanel>
  );
}

function EventDetailModule({ event }: { event: CalendarEvent; onBack: () => void }) {
  return (
    <ModulePanel title="Event Details" icon="calendar-clear-outline">
      <View style={styles.eventPageCard}>
        <View style={styles.eventPageDateBox}>
          <ThemedText style={styles.eventPageDay}>{formatDay(event.event_date)}</ThemedText>
          <ThemedText style={styles.eventPageMonth}>{formatMonth(event.event_date)}</ThemedText>
        </View>

        <ThemedText style={styles.eventPageTitle}>{event.event_name}</ThemedText>

        <View style={styles.eventInfoGrid}>
          <View style={styles.eventInfoItem}>
            <Ionicons name="calendar-outline" size={18} color="#1674E8" />
            <View style={styles.eventInfoCopy}>
              <ThemedText style={styles.eventInfoLabel}>Date</ThemedText>
              <ThemedText style={styles.eventInfoValue}>{formatFullDate(event.event_date)}</ThemedText>
            </View>
          </View>
          <View style={styles.eventInfoItem}>
            <Ionicons name="time-outline" size={18} color="#1674E8" />
            <View style={styles.eventInfoCopy}>
              <ThemedText style={styles.eventInfoLabel}>Time</ThemedText>
              <ThemedText style={styles.eventInfoValue}>{formatEventTime(event.event_time)}</ThemedText>
            </View>
          </View>
        </View>

        <View style={styles.eventMessageBox}>
          <ThemedText style={styles.eventInfoLabel}>Message</ThemedText>
          {renderLinkedMessage(event.message, styles.eventPageMessage, styles.messageLink)}
        </View>
      </View>
    </ModulePanel>
  );
}

function ReferralModule() {
  const [name, setName] = useState("");
  const [branch, setBranch] = useState("");
  const [course, setCourse] = useState("");
  const [trainerName, setTrainerName] = useState("");
  const [referralStudentName, setReferralStudentName] = useState("");
  const [mobile, setMobile] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [messageType, setMessageType] = useState<"success" | "error">("success");

  const submit = async () => {
    const trimmedName = name.trim();
    const trimmedBranch = branch.trim();
    const trimmedCourse = course.trim();
    const trimmedTrainerName = trainerName.trim();
    const trimmedReferralStudentName = referralStudentName.trim();
    const digits = mobile.replace(/\D/g, "");

    setMessage("");

    if (trimmedName.length < 2) {
      setMessageType("error");
      setMessage("Please enter a valid name.");
      return;
    }

    if (!trimmedBranch || !trimmedCourse || !trimmedTrainerName || !trimmedReferralStudentName) {
      setMessageType("error");
      setMessage("Please fill branch, course, trainer name, and referral student name.");
      return;
    }

    if (digits.length < 10 || digits.length > 15) {
      setMessageType("error");
      setMessage("Please enter a valid mobile number.");
      return;
    }

    setSaving(true);
    const result = await submitReferral({
      name: trimmedName,
      branch: trimmedBranch,
      course: trimmedCourse,
      trainer_name: trimmedTrainerName,
      referral_student_name: trimmedReferralStudentName,
      mobile: digits,
    });
    setSaving(false);

    if (result.success) {
      setName("");
      setBranch("");
      setCourse("");
      setTrainerName("");
      setReferralStudentName("");
      setMobile("");
      setMessageType("success");
      setMessage("Referral submitted successfully.");
    } else {
      setMessageType("error");
      setMessage(result.error || "Could not submit referral.");
    }
  };

  return (
    <ModulePanel title="Referral" icon="person-add-outline">
      <View style={styles.referralForm}>
        <View style={styles.referralReward}>
          <Ionicons name="gift-outline" size={22} color="#5523D2" />
          <View style={{ flex: 1 }}>
            <ThemedText style={styles.referralRewardTitle}>Refer and get rewarded</ThemedText>
            <ThemedText style={styles.referralRewardText}>
              Refer a student to IIE Pulse and earn a reward when they join.
            </ThemedText>
          </View>
        </View>

        <View style={styles.inputWrap}>
          <ThemedText style={styles.inputLabel}>Name *</ThemedText>
          <TextInput
            style={styles.referralInput}
            value={name}
            onChangeText={setName}
            placeholder="Enter name"
            placeholderTextColor="#98A2B3"
          />
        </View>

        <View style={styles.inputWrap}>
          <ThemedText style={styles.inputLabel}>Branch *</ThemedText>
          <View style={styles.referralPickerWrap}>
            <Picker
              selectedValue={branch}
              onValueChange={(value) => setBranch(String(value))}
              style={styles.referralPicker}
              dropdownIconColor="#A78BFA"
            >
              <Picker.Item label="Choose branch" value="" />
              {referralBranches.map((item) => (
                <Picker.Item key={item} label={item} value={item} />
              ))}
            </Picker>
          </View>
        </View>

        <View style={styles.inputWrap}>
          <ThemedText style={styles.inputLabel}>Course *</ThemedText>
          <View style={styles.referralPickerWrap}>
            <Picker
              selectedValue={course}
              onValueChange={(value) => setCourse(String(value))}
              style={styles.referralPicker}
              dropdownIconColor="#A78BFA"
            >
              <Picker.Item label="Choose course" value="" />
              {courseItems.map((item) => (
                <Picker.Item key={item.name} label={item.name} value={item.name} />
              ))}
            </Picker>
          </View>
        </View>

        <View style={styles.inputWrap}>
          <ThemedText style={styles.inputLabel}>Trainer Name *</ThemedText>
          <TextInput
            style={styles.referralInput}
            value={trainerName}
            onChangeText={setTrainerName}
            placeholder="Enter trainer name"
            placeholderTextColor="#98A2B3"
          />
        </View>

        <View style={styles.inputWrap}>
          <ThemedText style={styles.inputLabel}>Referral Student Name *</ThemedText>
          <TextInput
            style={styles.referralInput}
            value={referralStudentName}
            onChangeText={setReferralStudentName}
            placeholder="Enter referred student name"
            placeholderTextColor="#98A2B3"
          />
        </View>

        <View style={styles.inputWrap}>
          <ThemedText style={styles.inputLabel}>Mobile Number (Referral Student) *</ThemedText>
          <TextInput
            style={styles.referralInput}
            value={mobile}
            onChangeText={setMobile}
            placeholder="Enter mobile number"
            placeholderTextColor="#98A2B3"
            keyboardType="phone-pad"
            maxLength={15}
          />
        </View>

        {message ? (
          <ThemedText
            style={[
              styles.formMessage,
              messageType === "error" ? styles.formMessageError : styles.formMessageSuccess,
            ]}
          >
            {message}
          </ThemedText>
        ) : null}

        <Pressable
          style={[styles.submitButton, saving && styles.submitButtonDisabled]}
          onPress={submit}
          disabled={saving}
        >
          {saving ? <ActivityIndicator color="#FFFFFF" /> : null}
          <ThemedText style={styles.submitButtonText}>
            {saving ? "Submitting..." : "Submit"}
          </ThemedText>
        </Pressable>
      </View>
    </ModulePanel>
  );
}

type PracticeQuizItem = {
  id: number;
  title: string;
  description?: string;
  completed?: boolean;
  started?: boolean;
  correct_count?: number;
  wrong_count?: number;
  stars?: number;
  best_stars?: number;
  attempts?: number;
  unlock_at?: string | null;
  total_questions: number;
  duration_minutes: number;
  passing_marks: number;
  status?: string;
  category?: string;
  questions?: Array<{
    id: number;
    question_text: string;
    options: Array<{ key: string; text: string }>;
  }>;
};

function PracticeModule() {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [quizzes, setQuizzes] = useState<PracticeQuizItem[]>([]);
  const [sessionExpired, setSessionExpired] = useState(false);
  const [isPublicLearner, setIsPublicLearner] = useState(false);
  const [levelGroup, setLevelGroup] = useState(1);
  const [maxLevelGroup, setMaxLevelGroup] = useState(1);
  const selectedLevelGroup = useRef<number | null>(null);
  const [now, setNow] = useState(Date.now());
  const levelEntrance = useRef(new Animated.Value(0)).current;
  const energyPulse = useRef(new Animated.Value(0)).current;
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer); }, []);
  useEffect(() => {
    levelEntrance.setValue(0);
    Animated.timing(levelEntrance, { toValue: 1, duration: 550, easing: Easing.out(Easing.cubic), useNativeDriver: true }).start();
  }, [quizzes.length, levelGroup, levelEntrance]);
  useEffect(() => {
    const pulse = Animated.loop(Animated.sequence([
      Animated.timing(energyPulse, { toValue: 1, duration: 1100, useNativeDriver: true }),
      Animated.timing(energyPulse, { toValue: 0, duration: 1100, useNativeDriver: true }),
    ]));
    pulse.start();
    return () => pulse.stop();
  }, [energyPulse]);
  const [error, setError] = useState("");

  const loadPracticeQuizzes = async (silent = false, requestedGroup = selectedLevelGroup.current) => {
    if (!silent) setLoading(true);
    setError("");
    setSessionExpired(false);
    try {
      const guestRaw = await AsyncStorage.getItem("guest_session");
      let guest: { public_session?: string } | null = null;
      if (guestRaw) {
        try { guest = JSON.parse(guestRaw); } catch { await AsyncStorage.removeItem("guest_session"); }
      }
      setIsPublicLearner(!!guest?.public_session);
      const response = await api.get("/quiz/practice/", { params: { days: 1, ...(requestedGroup ? { group: requestedGroup } : {}), ...(guest?.public_session ? { public_session: guest.public_session } : {}) } });
      setQuizzes(response.data?.results || []);
      setLevelGroup(response.data?.group || 1);
      setMaxLevelGroup(response.data?.max_group || 1);
      selectedLevelGroup.current = response.data?.group || 1;
    } catch (err: any) {
      setError(err?.response?.data?.error || (err?.response?.status
        ? `Skillset could not load (server ${err.response.status}). Please try again.`
        : "Cannot reach the skillset server. Check your connection and try again."));
    } finally {
      setLoading(false);
    }
  };

  useFocusEffect(useCallback(() => {
    loadPracticeQuizzes();
    const refresh = setInterval(() => loadPracticeQuizzes(true), 300000);
    return () => clearInterval(refresh);
  }, []));

  return (
    <ModulePanel title="Skillset" icon="clipboard-outline">
      {loading ? (
        <ActivityIndicator size="large" color="#5523D2" />
      ) : error ? (
        <EmptyRow text={error} />
      ) : quizzes.length === 0 ? (
        <EmptyRow text="No skillset quizzes published yet." />
      ) : (
        <View style={styles.practiceList}>
          <View style={styles.practiceHero}>
            <View style={styles.practiceHeroIcon}>
              <Ionicons name="sparkles-outline" size={24} color="#FFFFFF" />
            </View>
            <View style={styles.practiceHeroCopy}>
              <ThemedText style={styles.practiceHeroTitle}>Skillset Hub</ThemedText>
              <ThemedText style={styles.practiceHeroText}>
                Complete 30 questions in each level. Feedback appears after each answer.
              </ThemedText>
              {!isPublicLearner && <ThemedText style={styles.practiceHeroText}>Full energy · Unlimited retakes</ThemedText>}
            </View>
          </View>

          {sessionExpired && <View style={{ padding: 14, marginBottom: 12, borderRadius: 6, backgroundColor: "#FFF1E6" }}><ThemedText style={{ color: "#7C3F19", marginBottom: 8 }}>Your sign-in is no longer valid for this server. Sign in again to continue practicing.</ThemedText><Pressable onPress={() => router.replace("/loginform" as any)}><ThemedText style={{ color: "#5523D2", fontWeight: "800" }}>Sign in again</ThemedText></Pressable></View>}

          {quizzes.map((quiz) => {
            const locked = !quiz.completed && (quiz.status || "available") !== "available" && (!quiz.unlock_at || Date.parse(quiz.unlock_at) > now);
            const available = !locked;
            return (
              <Animated.View key={quiz.id} style={[styles.practiceCard, locked && styles.practiceCardLocked, { opacity: levelEntrance, transform: [{ translateY: levelEntrance.interpolate({ inputRange: [0, 1], outputRange: [12, 0] }) }] }]}>
                <View style={styles.practiceHeader}>
                  <View style={styles.practiceIcon}>
                    <Ionicons name={locked ? "lock-closed-outline" : quiz.completed ? "trophy-outline" : "flash-outline"} size={23} color={locked ? "#986A30" : "#5523D2"} />
                  </View>
                  <View style={styles.practiceTitleWrap}>
                    <ThemedText style={styles.practiceTitle}>{quiz.title}</ThemedText>
                    <View style={styles.practiceSubRow}>
                      {!!quiz.category && (
                        <ThemedText style={styles.practiceCategory}>{quiz.category}</ThemedText>
                      )}
                      <ThemedText style={[styles.practiceStatus, available ? styles.practiceStatusReady : styles.practiceStatusLocked]}>
                        {available ? quiz.completed ? "Completed" : "Ready" : "Locked"}
                      </ThemedText>
                    </View>
                  </View>
                </View>
                {!!quiz.description && (
                  <ThemedText style={styles.practiceDescription}>{quiz.description}</ThemedText>
                )}
                <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 8 }}><ThemedText style={{ color: "#B77917", fontSize: 24, fontWeight: "900" }}>{"★".repeat(quiz.best_stars || 0)}{"☆".repeat(3 - (quiz.best_stars || 0))}</ThemedText><ThemedText style={{ color: "#665D70", fontSize: 12, fontWeight: "700" }}>{quiz.attempts || 0} attempts</ThemedText></View>
                <View accessibilityRole="progressbar" accessibilityLabel={`Level ${quiz.id} progress`} accessibilityValue={{ min: 0, max: 30, now: Math.min(30, (quiz.correct_count || 0) + (quiz.wrong_count || 0)) }} style={{ height: 9, borderRadius: 5, backgroundColor: "#E7E9E4", overflow: "hidden" }}><View style={{ height: "100%", width: `${Math.min(100, ((quiz.correct_count || 0) + (quiz.wrong_count || 0)) / 30 * 100)}%`, backgroundColor: "#35A16B" }} /></View>
                <ThemedText style={{ color: "#53645A", fontSize: 12, fontWeight: "700" }}>{Math.min(30, (quiz.correct_count || 0) + (quiz.wrong_count || 0))}/30 answered</ThemedText>
                {quiz.started && <View style={{ flexDirection: "row", gap: 16, marginBottom: 12 }}>
                  <ThemedText style={{ color: "#15803D", fontWeight: "700" }}>{quiz.correct_count || 0} Correct</ThemedText>
                  <ThemedText style={{ color: "#B94444", fontWeight: "700" }}>{quiz.wrong_count || 0} Wrong</ThemedText>
                </View>}
                {locked && <View style={{ flexDirection: "row", alignItems: "center", gap: 11, padding: 14, borderRadius: 8, borderWidth: 1, borderColor: "#C69A53", backgroundColor: "#FFF2D9" }}><Animated.View style={{ width: 38, height: 38, borderRadius: 8, backgroundColor: "#EAC77F", alignItems: "center", justifyContent: "center", opacity: energyPulse.interpolate({ inputRange: [0, 1], outputRange: [.65, 1] }), transform: [{ scale: energyPulse.interpolate({ inputRange: [0, 1], outputRange: [.94, 1.08] }) }] }}><Ionicons name={quiz.unlock_at ? "flash-outline" : "lock-closed-outline"} size={23} color="#70481F" /></Animated.View><View style={{ flex: 1, gap: 3 }}><ThemedText style={{ color: "#68421B", fontSize: 15, fontWeight: "900" }}>{quiz.unlock_at ? "Energy recharging" : "Level locked"}</ThemedText><ThemedText style={{ color: "#754E24", fontWeight: "800", fontSize: 13 }}>{quiz.unlock_at ? `${practiceTimeLeft(quiz.unlock_at, now)} until Level ${quiz.id}` : "Earn 1 star in the previous level"}</ThemedText>{quiz.unlock_at && <SkillsetEnergyGauge unlockAt={quiz.unlock_at} now={now} compact />}</View></View>}
                <Pressable
                  style={[
                    styles.practiceStartButton,
                    (!available || locked || sessionExpired) && styles.practiceStartButtonDisabled,
                  ]}
                  disabled={!available || locked || sessionExpired}
                  onPress={() =>
                    router.push({
                      pathname: "/(tabs)/app",
                      params: { quizId: String(quiz.id), mode: "practice" },
                    })
                  }
                >
                  <ThemedText style={styles.practiceStartText}>
                    {sessionExpired ? "Sign in again" : locked ? "Locked" : quiz.completed ? "View Result" : quiz.started ? "Continue Practice" : "Start Practice"}
                  </ThemedText>
                  <View style={styles.practiceStartIcon}>
                    <Ionicons name={available && !locked ? "arrow-forward" : "lock-closed-outline"} size={18} color="#5523D2" />
                  </View>
                </Pressable>
              </Animated.View>
            );
          })}
          {maxLevelGroup > 1 && <View style={{ flexDirection: "row", justifyContent: "space-between", gap: 12, marginTop: 6 }}>
            <Pressable disabled={levelGroup <= 1} onPress={() => loadPracticeQuizzes(false, levelGroup - 1)} style={[styles.practiceStartButton, { flex: 1 }, levelGroup <= 1 && styles.practiceStartButtonDisabled]}><ThemedText style={styles.practiceStartText}>Previous 10</ThemedText></Pressable>
            <Pressable disabled={levelGroup >= maxLevelGroup} onPress={() => loadPracticeQuizzes(false, levelGroup + 1)} style={[styles.practiceStartButton, { flex: 1 }, levelGroup >= maxLevelGroup && styles.practiceStartButtonDisabled]}><ThemedText style={styles.practiceStartText}>Next 10</ThemedText></Pressable>
          </View>}
        </View>
      )}
    </ModulePanel>
  );
}

function ContactModule() {
  return (
    <ModulePanel title="Contact Us" icon="business-outline">
      <View style={styles.contactHero}>
        <View style={styles.contactHeroIcon}>
          <Ionicons name="business-outline" size={34} color="#FFFFFF" />
        </View>
        <ThemedText style={styles.contactHeroTitle}>Our Locations</ThemedText>
        <ThemedText style={styles.contactHeroText}>
          Reach the nearest IIE branch for course guidance, admissions and support.
        </ThemedText>
      </View>

      <View style={styles.contactQuickActions}>
        <Pressable style={styles.contactQuickAction} onPress={() => openPhone(contactLocations[0].phone)}>
          <Ionicons name="call-outline" size={20} color="#5523D2" />
          <ThemedText style={styles.contactQuickText}>Call</ThemedText>
        </Pressable>
        <Pressable style={styles.contactQuickAction} onPress={() => openExternalLink(websiteUrl)}>
          <Ionicons name="globe-outline" size={20} color="#5523D2" />
          <ThemedText style={styles.contactQuickText}>Website</ThemedText>
        </Pressable>
        <Pressable style={styles.contactQuickAction} onPress={() => openExternalLink(instagramUrl)}>
          <Ionicons name="logo-instagram" size={20} color="#5523D2" />
          <ThemedText style={styles.contactQuickText}>Instagram</ThemedText>
        </Pressable>
      </View>

      <View style={styles.contactList}>
        {contactLocations.map((location, index) => (
          <View key={location.name} style={styles.contactCard}>
            <View style={styles.contactCardTop}>
              <View style={styles.contactNumberBadge}>
                <ThemedText style={styles.contactNumberText}>{index + 1}</ThemedText>
              </View>
              <View style={styles.contactTitleWrap}>
                <ThemedText style={styles.contactCardTitle}>{location.name}</ThemedText>
                <ThemedText style={styles.contactCardSub}>{location.branch}</ThemedText>
              </View>
            </View>

            <Pressable style={styles.contactInfoRow} onPress={() => openMap(location.mapUrl)}>
              <View style={styles.contactInfoIcon}>
                <Ionicons name="location-outline" size={19} color="#5523D2" />
              </View>
              <ThemedText style={styles.contactAddress}>{location.address}</ThemedText>
            </Pressable>

            <Pressable style={styles.contactInfoRow} onPress={() => openPhone(location.phone)}>
              <View style={styles.contactInfoIcon}>
                <Ionicons name="call-outline" size={18} color="#16A34A" />
              </View>
              <ThemedText style={styles.contactPhone}>{location.phone.replace("+91", "+91 ")}</ThemedText>
            </Pressable>

            <View style={styles.contactActions}>
              <Pressable style={styles.contactActionButton} onPress={() => openPhone(location.phone)}>
                <Ionicons name="call" size={16} color="#FFFFFF" />
                <ThemedText style={styles.contactActionText}>Call Branch</ThemedText>
              </Pressable>
              <Pressable style={styles.contactMapButton} onPress={() => openMap(location.mapUrl)}>
                <Ionicons name="navigate-outline" size={16} color="#5523D2" />
                <ThemedText style={styles.contactMapText}>Map</ThemedText>
              </Pressable>
            </View>
          </View>
        ))}
      </View>
    </ModulePanel>
  );
}


function AnnouncementModule() {
  const [announcements, setAnnouncements] = useState<AnnouncementItem[]>([]);
  const [activeSource, setActiveSource] = useState<AnnouncementSource>("admin");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadAnnouncements = useCallback(async () => {
    try {
      setError("");
      const response = await api.get("/student/announcements/");
      const data: AnnouncementItem[] = Array.isArray(response.data)
        ? response.data
        : response.data?.results || [];
      setAnnouncements(data);
    } catch (err: any) {
      setError(err?.response?.data?.error || "Failed to load announcements");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAnnouncements();
  }, [loadAnnouncements]);

  const sourceCounts = useMemo(() => ({
    admin: announcements.filter((item) => item.source === "admin").length,
    counselor: announcements.filter((item) => item.source === "counselor").length,
    trainer: announcements.filter((item) => item.source === "trainer").length,
  }), [announcements]);

  const filteredAnnouncements = useMemo(
    () => announcements.filter((item) => item.source === activeSource),
    [announcements, activeSource]
  );

  const sourceLabel: Record<AnnouncementSource, string> = {
    admin: "Admin",
    counselor: "Counselor",
    trainer: "Trainer",
  };

  const formatAudience = (item: AnnouncementItem) => {
    if (item.audience_label) return item.audience_label;
    if (item.recipient_type === "specific_batch") return "Specific Batch";
    if (item.recipient_type === "specific" || item.recipient_type === "specific_student") return "Selected Student";
    return "All Students";
  };

  return (
    <ModulePanel title="Announcements" icon="megaphone-outline">
      <View style={styles.announcementTabs}>
        {(["admin", "counselor", "trainer"] as AnnouncementSource[]).map((source) => {
          const active = activeSource === source;
          return (
            <Pressable
              key={source}
              style={[styles.announcementTab, active && styles.announcementTabActive]}
              onPress={() => setActiveSource(source)}
            >
              <ThemedText style={[styles.announcementTabText, active && styles.announcementTabTextActive]}>
                {sourceLabel[source]}
              </ThemedText>
              <View style={[styles.announcementCount, active && styles.announcementCountActive]}>
                <ThemedText style={[styles.announcementCountText, active && styles.announcementCountTextActive]}>
                  {sourceCounts[source]}
                </ThemedText>
              </View>
            </Pressable>
          );
        })}
      </View>

      {loading ? (
        <LoadingRow />
      ) : error ? (
        <EmptyRow text={error} />
      ) : filteredAnnouncements.length === 0 ? (
        <EmptyRow text={`No ${sourceLabel[activeSource].toLowerCase()} announcements found.`} />
      ) : (
        <View style={styles.announcementList}>
          {filteredAnnouncements.map((item) => (
            <View key={item.id} style={styles.announcementCard}>
              <View style={styles.announcementCardTop}>
                <View style={styles.announcementIconBadge}>
                  <Ionicons name="megaphone" size={18} color="#FFFFFF" />
                </View>
                <View style={styles.announcementTitleWrap}>
                  <ThemedText style={styles.announcementDate}>{formatNewsDate(item.created_at)}</ThemedText>
                  <ThemedText style={styles.announcementTitle} numberOfLines={2}>{item.title}</ThemedText>
                </View>
                <ThemedText style={styles.announcementSourcePill}>{item.source_label || sourceLabel[activeSource]}</ThemedText>
              </View>

              <ThemedText style={styles.announcementMessage}>{item.message}</ThemedText>

              <View style={styles.announcementMetaRow}>
                <Ionicons name="people-outline" size={15} color="#5523D2" />
                <ThemedText style={styles.announcementMetaText}>{formatAudience(item)}</ThemedText>
              </View>
            </View>
          ))}
        </View>
      )}
    </ModulePanel>
  );
}
function PlaceholderModule({ module }: { module: ModuleKey }) {
  const titles: Record<ModuleKey, string> = {
    home: "Home",
    gallery: "Gallery",
    awards: "Awards",
    practice: "Practice Your Skillset",
    calendar: "Calendar",
    eventDetail: "Event Details",
    announcement: "Announcement",
    news: "News",
    referral: "Referral",
    contact: "Contact Us",
    about: "About IIE",
    newsDetail: "News Details",
  };

  return (
    <ModulePanel title={titles[module]} icon="sparkles-outline">
      <View style={styles.placeholderBox}>
        <ThemedText style={styles.placeholderText}>
          {titles[module]} updates will appear here.
        </ThemedText>
      </View>
    </ModulePanel>
  );
}

function getCourseVisual(category: CourseCategory): {
  icon: keyof typeof Ionicons.glyphMap;
  color: string;
  softColor: string;
  cardColor: string;
  borderColor: string;
} {
  const visuals: Record<CourseCategory, {
    icon: keyof typeof Ionicons.glyphMap;
    color: string;
    softColor: string;
    cardColor: string;
    borderColor: string;
  }> = {
    "Cloud & DevOps": {
      icon: "cloud-done-outline",
      color: "#5523D2",
      softColor: "#F4EEFF",
      cardColor: "#FBF8FF",
      borderColor: "#D8B4FE",
    },
    Networking: {
      icon: "git-network-outline",
      color: "#1674E8",
      softColor: "#EEF6FF",
      cardColor: "#F7FBFF",
      borderColor: "#BFDBFE",
    },
    Cybersecurity: {
      icon: "shield-checkmark-outline",
      color: "#DC2626",
      softColor: "#FEF2F2",
      cardColor: "#FFFBFB",
      borderColor: "#FECACA",
    },
    "Data & AI": {
      icon: "analytics-outline",
      color: "#0891B2",
      softColor: "#ECFEFF",
      cardColor: "#F7FEFF",
      borderColor: "#A5F3FC",
    },
    Programming: {
      icon: "code-slash-outline",
      color: "#16A34A",
      softColor: "#ECFDF5",
      cardColor: "#F7FFF9",
      borderColor: "#BBF7D0",
    },
    "Office & Accounts": {
      icon: "calculator-outline",
      color: "#C2410C",
      softColor: "#FFF7ED",
      cardColor: "#FFFCF8",
      borderColor: "#FED7AA",
    },
    Design: {
      icon: "color-palette-outline",
      color: "#C026D3",
      softColor: "#FDF4FF",
      cardColor: "#FFFAFF",
      borderColor: "#F5D0FE",
    },
    Testing: {
      icon: "bug-outline",
      color: "#7C2D12",
      softColor: "#FFF7ED",
      cardColor: "#FFFCF8",
      borderColor: "#FDBA74",
    },
    Foundation: {
      icon: "desktop-outline",
      color: "#475569",
      softColor: "#F1F5F9",
      cardColor: "#F8FAFC",
      borderColor: "#CBD5E1",
    },
    Marketing: {
      icon: "megaphone-outline",
      color: "#5523D2",
      softColor: "#F5F3FF",
      cardColor: "#FBF9FF",
      borderColor: "#E9D5FF",
    },
  };

  return visuals[category];
}

function ModulePanel({
  title,
  icon,
  children,
}: {
  title: string;
  icon: keyof typeof Ionicons.glyphMap;
  children: React.ReactNode;
}) {
  return (
    <View style={styles.modulePanel}>
      <View style={styles.moduleHeader}>
        <View style={styles.moduleIcon}>
          <Ionicons name={icon} size={24} color="#5523D2" />
        </View>
        <ThemedText style={styles.moduleTitle}>{title}</ThemedText>
      </View>
      {children}
    </View>
  );
}

function LoadingRow() {
  return (
    <View style={styles.statusRow}>
      <ActivityIndicator color="#5523D2" />
      <ThemedText style={styles.statusText}>Loading updates...</ThemedText>
    </View>
  );
}

function EmptyRow({ text }: { text: string }) {
  return (
    <View style={styles.statusRow}>
      <ThemedText style={styles.statusText}>{text}</ThemedText>
    </View>
  );
}

function openMedia(url?: string | null) {
  if (url) Linking.openURL(url);
}

function toDateKey(date: Date) {
  const month = `${date.getMonth() + 1}`.padStart(2, "0");
  const day = `${date.getDate()}`.padStart(2, "0");
  return `${date.getFullYear()}-${month}-${day}`;
}

function formatDay(date: string) {
  return new Date(`${date}T00:00:00`).toLocaleDateString("en-IN", { day: "2-digit" });
}

function formatMonth(date: string) {
  return new Date(`${date}T00:00:00`).toLocaleDateString("en-IN", { month: "short" });
}

function formatFullDate(date: string) {
  return new Date(`${date}T00:00:00`).toLocaleDateString("en-IN", {
    weekday: "long",
    day: "2-digit",
    month: "long",
    year: "numeric",
  });
}

function formatEventTime(time: string) {
  if (!time) return "";
  return new Date(`2026-01-01T${time}`).toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatNewsDate(date?: string) {
  if (!date) return "IIE Update";
  const parsed = new Date(date);
  if (Number.isNaN(parsed.getTime())) return "IIE Update";
  return parsed.toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

function renderLinkedMessage(message: string, textStyle: any, linkStyle: any) {
  const urlPattern = /((?:https?:\/\/|www\.)[^\s]+)/g;
  const parts = message.split(urlPattern);

  return (
    <ThemedText style={textStyle}>
      {parts.map((part, index) => {
        if (!part.startsWith("http://") && !part.startsWith("https://") && !part.startsWith("www.")) {
          return part;
        }

        const tail = part.match(/[.,)\]]+$/)?.[0] || "";
        const cleanUrl = tail ? part.slice(0, -tail.length) : part;
        const openUrl = cleanUrl.startsWith("www.") ? `https://${cleanUrl}` : cleanUrl;
        return (
          <ThemedText
            key={`${cleanUrl}-${index}`}
            style={linkStyle}
            onPress={() => openExternalLink(openUrl)}
          >
            {cleanUrl}
            {tail}
          </ThemedText>
        );
      })}
    </ThemedText>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: "#FFFFFF",
  },
  scrollContent: {
    paddingHorizontal: 18,
    paddingTop: 20,
    paddingBottom: 112,
  },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
    marginBottom: 18,
  },
  menuButton: {
    width: 44,
    height: 44,
    borderRadius: 8,
    backgroundColor: "#F5F3FF",
    alignItems: "center",
    justifyContent: "center",
  },
  brandRow: {
    flex: 1,
    minWidth: 0,
    alignItems: "center",
    justifyContent: "center",
  },
  logoMark: {
    width: 78,
    height: 78,
    borderRadius: 18,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "transparent",
    overflow: "hidden",
  },
  logoImage: {
    width: 76,
    height: 76,
  },
  weeklyRatingCard: {
    width: 78,
    minHeight: 44,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 7,
    paddingVertical: 6,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: "#FDE68A",
    backgroundColor: "#FFFFFF",
    shadowColor: "#B45309",
    shadowOpacity: 0.1,
    shadowRadius: 8,
    shadowOffset: { width: 0, height: 4 },
    elevation: 4,
  },
  weeklyRatingScore: {
    marginTop: 2,
    color: "#2E1065",
    fontSize: 11,
    fontWeight: "900",
  },
  weeklyStarsRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 1,
  },
  headerTextLogo: {
    color: "#1F1335",
    fontSize: 18,
    fontWeight: "800",
  },
  notificationButton: {
    width: 44,
    height: 44,
    borderRadius: 8,
    backgroundColor: "#FFFFFF",
    alignItems: "center",
    justifyContent: "center",
    elevation: 5,
    shadowColor: "#5523D2",
    shadowOpacity: 0.14,
    shadowRadius: 10,
  },
  notificationDot: {
    position: "absolute",
    right: 10,
    top: 8,
    width: 9,
    height: 9,
    borderRadius: 5,
    backgroundColor: "#F43F6C",
  },
  drawerOverlay: {
    position: "absolute",
    left: 0,
    right: 0,
    top: 0,
    bottom: 0,
    backgroundColor: "rgba(15, 23, 42, 0.36)",
    zIndex: 8,
  },
  drawer: {
    position: "absolute",
    left: 0,
    top: 0,
    bottom: 0,
    width: 286,
    backgroundColor: "#5523D2",
    paddingTop: 48,
    paddingHorizontal: 18,
    paddingBottom: 18,
    zIndex: 9,
    elevation: 12,
    shadowColor: "#5523D2",
    shadowOpacity: 0.32,
    shadowRadius: 18,
    shadowOffset: { width: 6, height: 0 },
  },
  drawerHeader: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    marginBottom: 24,
  },
  logoMarkSmall: {
    width: 84,
    height: 84,
    borderRadius: 18,
    backgroundColor: "#FFFFFF",
    alignItems: "center",
    justifyContent: "center",
    overflow: "hidden",
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.42)",
  },
  logoImageSmall: {
    width: 80,
    height: 80,
  },
  drawerProfileImage: {
    width: "100%",
    height: "100%",
  },
  drawerTitle: {
    color: "#FFFFFF",
    fontSize: 20,
    fontWeight: "900",
  },
  drawerSubtitle: {
    color: "#EDE9FE",
    fontSize: 12,
    fontWeight: "700",
  },
  drawerList: {
    paddingBottom: 12,
  },
  drawerScroll: {
    flex: 1,
  },
  drawerItem: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    paddingVertical: 13,
    paddingHorizontal: 12,
    borderRadius: 8,
    marginBottom: 8,
    backgroundColor: "rgba(255,255,255,0.10)",
  },
  drawerItemActive: {
    backgroundColor: "#FFFFFF",
  },
  drawerItemText: {
    color: "#FFFFFF",
    fontSize: 15,
    fontWeight: "800",
    flex: 1,
  },
  drawerItemTextActive: {
    color: "#5523D2",
  },
  logoutItem: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    paddingVertical: 13,
    paddingHorizontal: 12,
    borderTopWidth: 1,
    borderTopColor: "rgba(255,255,255,0.22)",
    marginTop: 8,
    backgroundColor: "rgba(255,255,255,0.10)",
    borderRadius: 8,
  },
  logoutText: {
    color: "#FEE2E2",
    fontSize: 15,
    fontWeight: "800",
  },
  commonBottomNav: {
    position: "absolute",
    left: 14,
    right: 14,
    bottom: 12,
    minHeight: 68,
    borderRadius: 20,
    backgroundColor: "#5523D2",
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: 8,
    paddingVertical: 8,
    shadowColor: "#5523D2",
    shadowOpacity: 0.28,
    shadowRadius: 14,
    shadowOffset: { width: 0, height: 8 },
    elevation: 12,
  },
  bottomNavItem: {
    flex: 1,
    minHeight: 52,
    borderRadius: 14,
    alignItems: "center",
    justifyContent: "center",
    gap: 3,
  },
  bottomNavItemActive: {
    backgroundColor: "rgba(255,255,255,0.18)",
  },
  bottomNavText: {
    color: "#E9D5FF",
    fontSize: 10,
    fontWeight: "900",
    textAlign: "center",
  },
  bottomNavTextActive: {
    color: "#FFFFFF",
  },
  hero: {
    height: 276,
    position: "relative",
    marginBottom: 16,
    backgroundColor: "#1B0E34",
    borderRadius: 16,
    padding: 16,
    overflow: "hidden",
    borderWidth: 1,
    borderColor: "#3B2461",
  },
  heroDark: {
    backgroundColor: "#1F1335",
    borderColor: "#3B2461",
  },
  milestoneHero: {
    height: "auto",
    minHeight: 248,
    padding: 22,
    borderColor: "#375D56",
    backgroundColor: "#162E32",
  },
  milestoneKicker: { flexDirection: "row", alignItems: "center", gap: 7, marginBottom: 12 },
  milestoneKickerText: { color: "#86EFAC", fontSize: 11, fontWeight: "800" },
  milestoneIcon: { position: "absolute", right: 22, top: 20, opacity: 0.8 },
  milestoneTitle: { color: "#FFFFFF", fontSize: 27, lineHeight: 32, fontWeight: "900", maxWidth: "88%" },
  milestoneCopy: { color: "#D8E9E5", fontSize: 14, lineHeight: 21, marginTop: 12 },
  milestoneRules: { marginTop: 14, gap: 8 },
  milestoneRule: { color: "#FFFFFF", fontSize: 13, lineHeight: 19, paddingLeft: 12, borderLeftWidth: 2, borderLeftColor: "#86EFAC" },
  milestoneButton: { alignSelf: "flex-start", flexDirection: "row", alignItems: "center", gap: 12, marginTop: 20, paddingHorizontal: 15, paddingVertical: 11, borderRadius: 6, backgroundColor: "#227B67" },
  milestoneButtonText: { color: "#FFFFFF", fontSize: 14, fontWeight: "800" },
  welcomeBirthdayHero: {
    height: 248,
    position: "relative",
    marginBottom: 16,
    backgroundColor: "#5523D2",
    borderRadius: 16,
    padding: 18,
    overflow: "hidden",
    borderWidth: 1,
    borderColor: "#7C3AED",
    shadowColor: "#5523D2",
    shadowOpacity: 0.22,
    shadowRadius: 14,
    shadowOffset: { width: 0, height: 8 },
    elevation: 8,
  },
  welcomeBirthdayCopy: {
    width: "68%",
    zIndex: 2,
  },
  welcomeBirthdayKicker: {
    alignSelf: "flex-start",
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 999,
    overflow: "hidden",
    backgroundColor: "rgba(255,255,255,0.16)",
    color: "#FDE68A",
    fontSize: 10,
    fontWeight: "900",
    letterSpacing: 0.5,
    textTransform: "uppercase",
  },
  welcomeBirthdayTitle: {
    marginTop: 14,
    color: "#FFFFFF",
    fontSize: 30,
    lineHeight: 34,
    fontWeight: "900",
  },
  welcomeBirthdayName: {
    color: "#FDE68A",
    fontSize: 29,
    lineHeight: 33,
    fontWeight: "900",
  },
  welcomeBirthdayText: {
    marginTop: 8,
    color: "#EDE9FE",
    fontSize: 12,
    lineHeight: 18,
    fontWeight: "800",
  },
  welcomeBirthdayCake: {
    position: "absolute",
    right: 22,
    bottom: 20,
    fontSize: 72,
    zIndex: 3,
  },
  welcomeBirthdayBalloon: {
    position: "absolute",
    fontSize: 38,
    zIndex: 1,
  },
  welcomeBirthdayBalloonOne: {
    right: 94,
    top: 24,
  },
  welcomeBirthdayBalloonTwo: {
    right: 22,
    top: 38,
  },
  welcomeBirthdaySparkle: {
    position: "absolute",
    right: 73,
    bottom: 104,
    width: 48,
    height: 48,
    borderRadius: 18,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "rgba(255,255,255,0.14)",
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.18)",
    zIndex: 2,
  },
  welcomeBirthdayBurst: {
    position: "absolute",
    right: 82,
    top: 42,
    width: 18,
    height: 18,
    borderRadius: 9,
    borderWidth: 2,
    borderColor: "#FDE68A",
    zIndex: 1,
  },
  welcomeBirthdaySprinkle: {
    position: "absolute",
    top: 12,
    width: 7,
    height: 13,
    borderRadius: 4,
    zIndex: 4,
  },
  heroSlide: {
    height: "100%",
    width: "100%",
    position: "relative",
  },
  heroSocialSlide: { flex: 1, justifyContent: "center", gap: 8 },
  heroOfferSlide: { flex: 1, justifyContent: "center", paddingHorizontal: 4, paddingVertical: 4 },
  heroOfferTop: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", minHeight: 48 },
  heroOfferLogo: { width: 72, height: 36, tintColor: "#FFFFFF" },
  heroOfferTitle: { color: "#FFFFFF", fontSize: 25, lineHeight: 28, fontWeight: "900", marginTop: 5 },
  heroOfferDescription: { color: "#E9E2F7", fontSize: 14, lineHeight: 18, fontWeight: "700", marginTop: 5 },
  heroOfferLine: { width: 92, height: 4, borderRadius: 3, marginTop: 8 },
  heroOfferInterest: { alignSelf: "flex-start", backgroundColor: "#D9F3E8", borderRadius: 6, paddingHorizontal: 14, paddingVertical: 8, marginTop: 10 },
  heroOfferInterestDisabled: { opacity: 0.75 },
  heroOfferInterestText: { color: "#123B30", fontSize: 14, fontWeight: "800" },
  heroOfferFooter: { color: "#D8CDE9", fontSize: 11, fontWeight: "800", marginTop: 9 },
  heroSocialTitle: { color: "#FFFFFF", fontSize: 25, fontWeight: "900" },
  heroSocialSubtitle: { color: "#D8CDE9", fontSize: 13, marginBottom: 4 },
  heroSocialGrid: { flexDirection: "row", flexWrap: "wrap", gap: 9 },
  heroSocialLink: { width: "48%", height: 69, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8, borderWidth: 1, borderColor: "#635279", borderRadius: 8, backgroundColor: "#302243" },
  heroSocialLabel: { color: "#FFFFFF", fontSize: 14, fontWeight: "800" },
  heroCopy: {
    width: "60%",
    minHeight: 190,
    paddingBottom: 34,
    zIndex: 2,
  },
  heroCopyProud: {
    width: "52%",
    paddingTop: 6,
    minHeight: 215,
    paddingBottom: 42,
  },
  heroKickerPill: {
    alignSelf: "flex-start",
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    borderRadius: 999,
    paddingHorizontal: 9,
    paddingVertical: 4,
    marginBottom: 7,
  },
  heroKickerText: {
    fontSize: 10,
    fontWeight: "900",
    letterSpacing: 0.4,
    textTransform: "uppercase",
  },
  heroTitle: {
    color: "#FFFFFF",
    fontSize: 26,
    lineHeight: 31,
    fontWeight: "900",
  },
  heroTitleDark: {
    color: "#FFFFFF",
  },
  heroHighlight: {
    color: "#C4B5FD",
    fontSize: 26,
    lineHeight: 31,
    fontWeight: "900",
  },
  heroHighlightDark: {
    color: "#C4B5FD",
  },
  heroSubtitle: {
    color: "#DDD6FE",
    fontSize: 14,
    lineHeight: 21,
    fontWeight: "700",
    marginTop: 8,
  },
  heroSubtitleDark: {
    color: "#DDD6FE",
  },
  heroSubtitleProud: {
    fontStyle: "italic",
    marginTop: 8,
  },
  heroDetail: {
    fontSize: 12,
    lineHeight: 18,
    fontWeight: "900",
    marginTop: 5,
    textShadowColor: "rgba(0,0,0,0.18)",
    textShadowOffset: { width: 0, height: 1 },
    textShadowRadius: 2,
  },
  heroLines: {
    flexDirection: "row",
    gap: 8,
    marginVertical: 9,
  },
  heroLineLong: {
    width: 52,
    height: 5,
    borderRadius: 3,
    backgroundColor: "#5523D2",
  },
  heroLineShort: {
    width: 24,
    height: 5,
    borderRadius: 3,
    backgroundColor: "#5523D2",
  },
  joinButton: {
    width: 136,
    backgroundColor: "#5523D2",
    borderRadius: 14,
    paddingVertical: 10,
    paddingLeft: 15,
    paddingRight: 8,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  joinText: {
    color: "#FFFFFF",
    fontSize: 14,
    fontWeight: "900",
  },
  joinArrow: {
    width: 34,
    height: 34,
    borderRadius: 17,
    backgroundColor: "#FFFFFF",
    alignItems: "center",
    justifyContent: "center",
  },
  proudBadge: {
    alignSelf: "flex-start",
    borderRadius: 12,
    paddingHorizontal: 14,
    paddingVertical: 8,
  },
  proudBadgeText: {
    color: "#FFFFFF",
    fontSize: 13,
    fontWeight: "900",
  },
  heroArt: {
    position: "absolute",
    right: 14,
    bottom: 56,
    width: 124,
    height: 112,
    alignItems: "center",
    justifyContent: "center",
    zIndex: 1,
  },
  heroArtProud: {
    right: 10,
    bottom: 66,
    width: 116,
    height: 116,
  },
  heroStudentsImage: {
    width: "100%",
    height: "100%",
  },
  proudArtCard: {
    width: 112,
    height: 112,
    borderRadius: 30,
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.75)",
    shadowColor: "#111827",
    shadowOpacity: 0.12,
    shadowRadius: 14,
    shadowOffset: { width: 0, height: 8 },
    elevation: 4,
  },
  proudArtHalo: {
    position: "absolute",
    width: 80,
    height: 80,
    borderRadius: 40,
    borderWidth: 2,
    opacity: 0.22,
  },
  proudArtIcon: {
    width: 60,
    height: 60,
    borderRadius: 22,
    alignItems: "center",
    justifyContent: "center",
  },
  proudDollRow: {
    position: "absolute",
    bottom: 11,
    flexDirection: "row",
    gap: 7,
  },
  proudDoll: {
    width: 15,
    height: 15,
    borderRadius: 8,
    opacity: 0.58,
  },
  proudDollSmall: {
    width: 11,
    height: 11,
    marginTop: 4,
    opacity: 0.38,
  },
  heroDots: {
    position: "absolute",
    left: 20,
    bottom: 10,
    flexDirection: "row",
    gap: 6,
  },
  heroDot: {
    width: 7,
    height: 7,
    borderRadius: 4,
    backgroundColor: "rgba(255,255,255,0.3)",
  },
  heroDotActive: {
    width: 22,
  },
  aiGlow: {
    position: "absolute",
    width: 136,
    height: 136,
    borderRadius: 68,
    backgroundColor: "#EEE7FF",
    borderWidth: 1,
    borderColor: "#D9CCFF",
  },
  aiAntenna: {
    position: "absolute",
    top: 14,
    width: 6,
    height: 18,
    borderRadius: 4,
    backgroundColor: "#7C3AED",
  },
  aiHead: {
    position: "absolute",
    top: 28,
    width: 88,
    height: 68,
    borderRadius: 24,
    backgroundColor: "#FFFFFF",
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 2,
    borderColor: "#C8B9FF",
    shadowColor: "#5523D2",
    shadowOpacity: 0.18,
    shadowRadius: 12,
    shadowOffset: { width: 0, height: 7 },
    elevation: 5,
  },
  aiFace: {
    width: 58,
    height: 28,
    borderRadius: 14,
    backgroundColor: "#1F1335",
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 12,
  },
  aiEye: {
    width: 8,
    height: 8,
    borderRadius: 4,
    backgroundColor: "#A78BFA",
  },
  aiSmile: {
    width: 24,
    height: 5,
    borderRadius: 5,
    backgroundColor: "#D9CCFF",
    marginTop: 8,
  },
  aiBody: {
    position: "absolute",
    top: 92,
    width: 72,
    height: 58,
    borderRadius: 22,
    backgroundColor: "#5523D2",
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 4,
    borderColor: "#FFFFFF",
  },
  aiChestLine: {
    width: 30,
    height: 6,
    borderRadius: 6,
    backgroundColor: "#C4B5FD",
    marginBottom: 8,
  },
  aiChestDot: {
    width: 12,
    height: 12,
    borderRadius: 6,
    backgroundColor: "#22C55E",
  },
  aiArmLeft: {
    position: "absolute",
    left: 20,
    top: 104,
    width: 22,
    height: 44,
    borderRadius: 14,
    backgroundColor: "#7C3AED",
    transform: [{ rotate: "12deg" }],
  },
  aiArmRight: {
    position: "absolute",
    right: 20,
    top: 104,
    width: 22,
    height: 44,
    borderRadius: 14,
    backgroundColor: "#7C3AED",
    transform: [{ rotate: "-12deg" }],
  },
  aiBase: {
    position: "absolute",
    bottom: 10,
    width: 76,
    height: 14,
    borderRadius: 14,
    backgroundColor: "#111827",
  },
  aiSparkOne: {
    position: "absolute",
    top: 30,
    right: 6,
    width: 14,
    height: 14,
    borderRadius: 7,
    backgroundColor: "#22C55E",
    borderWidth: 3,
    borderColor: "#FBF9FF",
  },
  aiSparkTwo: {
    position: "absolute",
    top: 62,
    left: 4,
    width: 10,
    height: 10,
    borderRadius: 5,
    backgroundColor: "#F97316",
    borderWidth: 2,
    borderColor: "#FBF9FF",
  },
  flashNews: {
    backgroundColor: "#5523D2",
    borderRadius: 8,
    padding: 13,
    marginBottom: 16,
    overflow: "hidden",
    borderWidth: 1,
    borderColor: "#7652F0",
  },
  flashTopRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: 10,
  },
  flashBadge: {
    backgroundColor: "#F97316",
    borderRadius: 8,
    paddingHorizontal: 10,
    paddingVertical: 7,
    alignItems: "center",
    flexDirection: "row",
    gap: 3,
  },
  flashBadgeText: {
    color: "#FFFFFF",
    fontSize: 10,
    fontWeight: "900",
  },
  carouselCount: {
    color: "#FDE68A",
    fontSize: 12,
    fontWeight: "900",
  },
  carouselBody: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  },
  carouselControl: {
    width: 34,
    height: 34,
    borderRadius: 17,
    backgroundColor: "#FFFFFF",
    alignItems: "center",
    justifyContent: "center",
  },
  carouselSlide: {
    flex: 1,
    minHeight: 56,
    justifyContent: "center",
  },
  flashCopy: {
    flex: 1,
  },
  flashTitle: {
    color: "#FFFFFF",
    fontSize: 16,
    fontWeight: "900",
  },
  flashText: {
    color: "#EEE7FF",
    fontSize: 12,
    lineHeight: 18,
    fontWeight: "700",
    marginTop: 3,
  },
  carouselIndicators: {
    flexDirection: "row",
    flexWrap: "wrap",
    alignItems: "center",
    justifyContent: "center",
    gap: 7,
    marginTop: 12,
  },
  carouselDot: {
    width: 7,
    height: 7,
    borderRadius: 4,
    backgroundColor: "rgba(255,255,255,0.42)",
  },
  carouselDotActive: {
    width: 22,
    backgroundColor: "#FFFFFF",
  },
  errorText: {
    color: "#DC2626",
    fontSize: 13,
    fontWeight: "700",
    marginBottom: 12,
  },
  courseSection: {
    backgroundColor: "#FDFCFF",
    borderRadius: 20,
    borderWidth: 1,
    borderColor: "#E9D5FF",
    padding: 12,
    marginBottom: 16,
    shadowColor: "#5523D2",
    shadowOpacity: 0.08,
    shadowRadius: 14,
    shadowOffset: { width: 0, height: 6 },
    elevation: 3,
  },
  courseHeading: {
    minHeight: 44,
    borderRadius: 14,
    backgroundColor: "#FFFFFF",
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 10,
    gap: 9,
    marginBottom: 12,
  },
  courseHeadingIcon: {
    width: 32,
    height: 32,
    borderRadius: 12,
    backgroundColor: "#F5F3FF",
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 1,
    borderColor: "#DDD6FE",
  },
  courseHeadingTitle: {
    color: "#2E1065",
    fontSize: 18,
    lineHeight: 23,
    fontWeight: "900",
  },
  courseGrid: {
    gap: 11,
  },
  courseCard: {
    width: "100%",
    minHeight: 106,
    borderRadius: 16,
    backgroundColor: "#FFFFFF",
    borderWidth: 1,
    borderColor: "#E9D5FF",
    padding: 13,
    overflow: "hidden",
    shadowColor: "#5523D2",
    shadowOpacity: 0.08,
    shadowRadius: 12,
    shadowOffset: { width: 0, height: 6 },
    elevation: 3,
  },
  courseCardContent: {
    flexDirection: "row",
    alignItems: "center",
    gap: 13,
    paddingRight: 42,
  },
  courseIconTile: {
    width: 56,
    height: 56,
    borderRadius: 18,
    alignItems: "center",
    justifyContent: "center",
  },
  courseCopy: {
    flex: 1,
    minWidth: 0,
  },
  courseTitle: {
    color: "#111827",
    fontSize: 16,
    lineHeight: 21,
    fontWeight: "900",
  },
  courseMetaRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    marginTop: 7,
  },
  courseMetaDot: {
    width: 6,
    height: 6,
    borderRadius: 3,
  },
  courseMetaText: {
    flex: 1,
    color: "#4B5563",
    fontSize: 10.5,
    fontWeight: "800",
  },
  courseArrowButton: {
    position: "absolute",
    right: 13,
    top: 37,
    width: 34,
    height: 34,
    borderRadius: 12,
    alignItems: "center",
    justifyContent: "center",
  },
  courseBottomLine: {
    position: "absolute",
    left: 0,
    bottom: 0,
    width: 76,
    height: 3,
    borderTopRightRadius: 3,
  },
  courseToggle: {
    minHeight: 46,
    borderRadius: 16,
    backgroundColor: "#FFFFFF",
    borderWidth: 1,
    borderColor: "#E9D5FF",
    alignItems: "center",
    justifyContent: "center",
    flexDirection: "row",
    gap: 6,
    marginTop: 2,
    shadowColor: "#5523D2",
    shadowOpacity: 0.08,
    shadowRadius: 8,
    shadowOffset: { width: 0, height: 4 },
    elevation: 2,
  },
  courseToggleText: {
    color: "#5523D2",
    fontSize: 13,
    fontWeight: "900",
  },
  homeCalendarCard: {
    backgroundColor: "#071846",
    borderRadius: 8,
    padding: 14,
    marginBottom: 16,
  },
  homeCalendarHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: 12,
  },
  homeCalendarKicker: {
    color: "#9CC9FF",
    fontSize: 11,
    fontWeight: "900",
    textTransform: "uppercase",
  },
  homeCalendarTitle: {
    color: "#FFFFFF",
    fontSize: 20,
    fontWeight: "900",
  },
  homeCalendarButton: {
    width: 38,
    height: 38,
    borderRadius: 8,
    backgroundColor: "#1674E8",
    alignItems: "center",
    justifyContent: "center",
  },
  eventCarousel: {
    gap: 10,
    paddingRight: 4,
  },
  eventSlide: {
    width: 254,
    minHeight: 112,
    borderRadius: 8,
    backgroundColor: "#FFFFFF",
    padding: 12,
    flexDirection: "row",
    gap: 12,
    borderWidth: 1,
    borderColor: "#E5E7EB",
    transform: [{ scale: 0.97 }],
  },
  eventSlideActive: {
    borderColor: "#22C55E",
    shadowColor: "#16A34A",
    shadowOpacity: 0.16,
    shadowRadius: 10,
    shadowOffset: { width: 0, height: 5 },
    elevation: 4,
    transform: [{ scale: 1 }],
  },
  eventSlideEmpty: {
    width: 254,
    minHeight: 112,
    borderRadius: 8,
    backgroundColor: "#FFFFFF",
    padding: 14,
    justifyContent: "center",
  },
  eventDatePill: {
    width: 58,
    borderRadius: 8,
    backgroundColor: "#EAF3FF",
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 1,
    borderColor: "#C7DBFF",
  },
  eventDatePillActive: {
    backgroundColor: "#DCFCE7",
    borderColor: "#22C55E",
  },
  eventDateDay: {
    color: "#1674E8",
    fontSize: 23,
    fontWeight: "900",
  },
  eventDateMonth: {
    color: "#071846",
    fontSize: 11,
    fontWeight: "900",
    textTransform: "uppercase",
  },
  eventSlideCopy: {
    flex: 1,
  },
  eventSlideTitle: {
    color: "#071846",
    fontSize: 15,
    fontWeight: "900",
  },
  eventSlideTime: {
    color: "#16A34A",
    fontSize: 12,
    fontWeight: "900",
    marginTop: 3,
  },
  eventSlideMessage: {
    color: "#475467",
    fontSize: 12,
    lineHeight: 18,
    fontWeight: "700",
    marginTop: 5,
  },
  eventDetailCard: {
    marginTop: 12,
    borderRadius: 8,
    backgroundColor: "#FFFFFF",
    padding: 13,
  },
  eventDetailHeader: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 10,
  },
  eventDetailIcon: {
    width: 36,
    height: 36,
    borderRadius: 8,
    backgroundColor: "#EAF3FF",
    alignItems: "center",
    justifyContent: "center",
  },
  eventDetailTitleWrap: {
    flex: 1,
  },
  eventDetailTitle: {
    color: "#071846",
    fontSize: 16,
    fontWeight: "900",
  },
  eventDetailMeta: {
    color: "#1674E8",
    fontSize: 11,
    lineHeight: 17,
    fontWeight: "900",
    marginTop: 3,
  },
  eventDetailClose: {
    width: 30,
    height: 30,
    borderRadius: 8,
    backgroundColor: "#F2F4F7",
    alignItems: "center",
    justifyContent: "center",
  },
  eventDetailMessage: {
    color: "#475467",
    fontSize: 13,
    lineHeight: 20,
    fontWeight: "700",
    marginTop: 10,
  },
  connectedBanner: {
    backgroundColor: "#5523D2",
    borderRadius: 8,
    minHeight: 132,
    padding: 18,
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
  },
  bannerIcon: {
    width: 50,
    height: 50,
    borderRadius: 25,
    backgroundColor: "#FFFFFF",
    alignItems: "center",
    justifyContent: "center",
  },
  bannerCopy: {
    flex: 1,
  },
  bannerTitle: {
    color: "#FFFFFF",
    fontSize: 18,
    fontWeight: "900",
    marginBottom: 8,
  },
  bannerText: {
    color: "#FFFFFF",
    fontSize: 13,
    lineHeight: 20,
    fontWeight: "600",
  },
  socialLinks: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
    marginTop: 12,
  },
  socialButton: {
    width: 38,
    height: 38,
    borderRadius: 19,
    backgroundColor: "#FFFFFF",
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
  },
  socialButtonText: {
    color: "#5523D2",
    fontSize: 12,
    fontWeight: "900",
  },
  contactHero: {
    backgroundColor: "#0B1220",
    borderRadius: 8,
    padding: 22,
    alignItems: "center",
    marginBottom: 14,
  },
  contactHeroIcon: {
    width: 66,
    height: 66,
    borderRadius: 20,
    backgroundColor: "#5523D2",
    alignItems: "center",
    justifyContent: "center",
    marginBottom: 13,
  },
  contactHeroTitle: {
    color: "#FFFFFF",
    fontSize: 27,
    lineHeight: 34,
    fontWeight: "900",
    textAlign: "center",
  },
  contactHeroText: {
    color: "#CBD5E1",
    fontSize: 13,
    lineHeight: 20,
    fontWeight: "700",
    textAlign: "center",
    marginTop: 8,
  },
  contactQuickActions: {
    flexDirection: "row",
    gap: 9,
    marginBottom: 14,
  },
  contactQuickAction: {
    flex: 1,
    minHeight: 70,
    borderRadius: 8,
    backgroundColor: "#F5F3FF",
    borderWidth: 1,
    borderColor: "#E9D5FF",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
  },
  contactQuickText: {
    color: "#5523D2",
    fontSize: 12,
    fontWeight: "900",
  },
  contactList: {
    gap: 13,
  },
  contactCard: {
    backgroundColor: "#FFFFFF",
    borderRadius: 8,
    borderWidth: 1,
    borderColor: "#E5E7EB",
    padding: 14,
    shadowColor: "#0F172A",
    shadowOpacity: 0.08,
    shadowRadius: 12,
    shadowOffset: { width: 0, height: 6 },
    elevation: 3,
  },
  contactCardTop: {
    flexDirection: "row",
    alignItems: "center",
    gap: 11,
    marginBottom: 13,
  },
  contactNumberBadge: {
    width: 38,
    height: 38,
    borderRadius: 12,
    backgroundColor: "#5523D2",
    alignItems: "center",
    justifyContent: "center",
  },
  contactNumberText: {
    color: "#FFFFFF",
    fontSize: 16,
    fontWeight: "900",
  },
  contactTitleWrap: {
    flex: 1,
  },
  contactCardTitle: {
    color: "#111827",
    fontSize: 18,
    lineHeight: 23,
    fontWeight: "900",
  },
  contactCardSub: {
    color: "#6B7280",
    fontSize: 12,
    fontWeight: "800",
    marginTop: 2,
  },
  contactInfoRow: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 10,
    paddingVertical: 9,
  },
  contactInfoIcon: {
    width: 32,
    height: 32,
    borderRadius: 10,
    backgroundColor: "#F5F3FF",
    alignItems: "center",
    justifyContent: "center",
  },
  contactAddress: {
    flex: 1,
    color: "#1F2937",
    fontSize: 13.5,
    lineHeight: 21,
    fontWeight: "800",
    textDecorationLine: "underline",
  },
  contactPhone: {
    color: "#111827",
    fontSize: 15,
    lineHeight: 22,
    fontWeight: "900",
    textDecorationLine: "underline",
  },
  contactActions: {
    flexDirection: "row",
    gap: 9,
    marginTop: 8,
  },
  contactActionButton: {
    flex: 1,
    minHeight: 42,
    borderRadius: 8,
    backgroundColor: "#5523D2",
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 7,
  },
  contactActionText: {
    color: "#FFFFFF",
    fontSize: 13,
    fontWeight: "900",
  },
  contactMapButton: {
    minWidth: 92,
    minHeight: 42,
    borderRadius: 8,
    backgroundColor: "#F5F3FF",
    borderWidth: 1,
    borderColor: "#E9D5FF",
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
  },
  contactMapText: {
    color: "#5523D2",
    fontSize: 13,
    fontWeight: "900",
  },
  modulePanel: {
    backgroundColor: "#FFFFFF",
  },
  moduleHeader: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    marginBottom: 18,
  },
  moduleIcon: {
    width: 48,
    height: 48,
    borderRadius: 8,
    backgroundColor: "#F5F3FF",
    alignItems: "center",
    justifyContent: "center",
  },
  moduleTitle: {
    color: "#071846",
    fontSize: 26,
    fontWeight: "900",
  },
  mediaTabs: {
    flexDirection: "row",
    gap: 10,
    padding: 5,
    borderRadius: 999,
    backgroundColor: "#F5F3FF",
    marginBottom: 16,
  },
  mediaTab: {
    flex: 1,
    minHeight: 44,
    borderRadius: 999,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 7,
  },
  mediaTabActive: {
    backgroundColor: "#5523D2",
  },
  mediaTabText: {
    color: "#5523D2",
    fontSize: 13,
    fontWeight: "900",
  },
  mediaTabTextActive: {
    color: "#FFFFFF",
  },
  folderList: {
    gap: 16,
  },
  folderCard: {
    borderRadius: 18,
    backgroundColor: "#FFFFFF",
    borderWidth: 1,
    borderColor: "#E9D5FF",
    padding: 12,
    shadowColor: "#5523D2",
    shadowOpacity: 0.08,
    shadowRadius: 10,
    shadowOffset: { width: 0, height: 5 },
    elevation: 2,
  },
  folderHeader: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    marginBottom: 12,
  },
  folderIcon: {
    width: 40,
    height: 40,
    borderRadius: 14,
    backgroundColor: "#F5F3FF",
    alignItems: "center",
    justifyContent: "center",
  },
  folderTitle: {
    color: "#071846",
    fontSize: 15,
    fontWeight: "900",
  },
  folderMeta: {
    color: "#64748B",
    fontSize: 11,
    fontWeight: "700",
    marginTop: 2,
  },
  folderBackButton: {
    alignSelf: "flex-start",
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: 999,
    backgroundColor: "#F5F3FF",
    marginBottom: 14,
  },
  folderBackText: {
    color: "#5523D2",
    fontSize: 12,
    fontWeight: "900",
  },
  folderPreviewRow: {
    flexDirection: "row",
    alignItems: "center",
    marginTop: 2,
    minHeight: 48,
  },
  folderPreviewTile: {
    width: 54,
    height: 42,
    borderRadius: 12,
    borderWidth: 2,
    borderColor: "#FFFFFF",
    overflow: "hidden",
    backgroundColor: "#EDE9FE",
  },
  folderPreviewOverlap: {
    marginLeft: -12,
  },
  folderPreviewImage: {
    width: "100%",
    height: "100%",
  },
  folderPreviewVideo: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#111827",
  },
  folderPreviewMore: {
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#1F1335",
  },
  folderPreviewMoreText: {
    color: "#FFFFFF",
    fontSize: 12,
    fontWeight: "900",
  },
  awardsHero: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    backgroundColor: "#1F1335",
    borderRadius: 22,
    padding: 16,
    marginBottom: 16,
    borderWidth: 1,
    borderColor: "#A855F7",
  },
  awardsHeroIcon: {
    width: 54,
    height: 54,
    borderRadius: 18,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#FDE68A",
  },
  awardsHeroEmoji: {
    fontSize: 28,
  },
  awardsHeroTitle: {
    color: "#FFFFFF",
    fontSize: 18,
    fontWeight: "900",
  },
  awardsHeroText: {
    color: "#DDD6FE",
    fontSize: 12,
    lineHeight: 17,
    marginTop: 3,
    fontWeight: "700",
  },
  awardFolderList: {
    gap: 14,
  },
  awardFolderCard: {
    borderRadius: 22,
    backgroundColor: "#FFFFFF",
    borderWidth: 1,
    borderColor: "#E9D5FF",
    padding: 14,
    shadowColor: "#5523D2",
    shadowOpacity: 0.12,
    shadowRadius: 14,
    shadowOffset: { width: 0, height: 8 },
    elevation: 3,
  },
  awardOpenCard: {
    borderRadius: 22,
    backgroundColor: "#FFFFFF",
    borderWidth: 1,
    borderColor: "#E9D5FF",
    padding: 14,
  },
  awardFolderHeader: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    marginBottom: 12,
  },
  awardFolderIcon: {
    width: 46,
    height: 46,
    borderRadius: 16,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#FEF3C7",
  },
  awardFolderEmoji: {
    fontSize: 22,
  },
  awardFolderTitle: {
    color: "#160D2E",
    fontSize: 16,
    fontWeight: "900",
  },
  awardFolderMeta: {
    color: "#7C3AED",
    fontSize: 12,
    fontWeight: "800",
    marginTop: 2,
  },
  awardChevron: {
    width: 34,
    height: 34,
    borderRadius: 17,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#5523D2",
  },
  awardBackButton: {
    alignSelf: "flex-start",
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: 999,
    backgroundColor: "#F5F3FF",
    marginBottom: 14,
  },
  awardGrid: {
    gap: 14,
  },
  awardGalleryTile: {
    width: "48%",
    borderRadius: 8,
    backgroundColor: "#EEF6FF",
    overflow: "hidden",
    marginBottom: 14,
    borderWidth: 1,
    borderColor: "#E9D5FF",
  },
  awardGalleryBody: {
    minHeight: 82,
  },
  awardTile: {
    borderRadius: 20,
    overflow: "hidden",
    backgroundColor: "#FFFFFF",
    borderWidth: 1,
    borderColor: "#E9D5FF",
    shadowColor: "#5523D2",
    shadowOpacity: 0.08,
    shadowRadius: 10,
    shadowOffset: { width: 0, height: 6 },
    elevation: 2,
  },
  awardImage: {
    width: "100%",
    height: 190,
    backgroundColor: "#EDE9FE",
  },
  awardTileBody: {
    padding: 13,
  },
  awardBadgeRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
    marginBottom: 7,
  },
  awardBadgeText: {
    color: "#7C2D12",
    fontSize: 11,
    fontWeight: "900",
    backgroundColor: "#FEF3C7",
    paddingHorizontal: 9,
    paddingVertical: 5,
    borderRadius: 999,
  },
  awardDate: {
    color: "#64748B",
    fontSize: 10,
    fontWeight: "800",
  },
  awardTitle: {
    color: "#160D2E",
    fontSize: 16,
    lineHeight: 21,
    fontWeight: "900",
  },
  galleryGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    justifyContent: "space-between",
  },
  galleryTile: {
    width: "48%",
    borderRadius: 8,
    backgroundColor: "#EEF6FF",
    overflow: "hidden",
    marginBottom: 14,
  },
  galleryImage: {
    width: "100%",
    height: 126,
    backgroundColor: "#DCEBFF",
  },
  tileTitle: {
    color: "#071846",
    fontSize: 13,
    fontWeight: "800",
    padding: 10,
  },
  awardDescription: {
    color: "#64748B",
    fontSize: 11,
    lineHeight: 16,
    paddingHorizontal: 10,
    paddingBottom: 10,
  },
  awardDescriptionHighlight: {
    color: "#F8FAFC",
    fontSize: 14,
    lineHeight: 20,
    fontWeight: "900",
    paddingHorizontal: 12,
    paddingVertical: 12,
    backgroundColor: "#111827",
  },
  listItem: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    backgroundColor: "#F4EEFF",
    borderRadius: 8,
    padding: 14,
    marginBottom: 12,
  },
  listIcon: {
    width: 44,
    height: 44,
    borderRadius: 22,
    backgroundColor: "#5523D2",
    alignItems: "center",
    justifyContent: "center",
  },
  listTextWrap: {
    flex: 1,
  },
  listTitle: {
    color: "#071846",
    fontSize: 15,
    fontWeight: "900",
  },
  listSubtitle: {
    color: "#667085",
    fontSize: 12,
    fontWeight: "700",
    marginTop: 3,
  },
  vlogList: {
    gap: 14,
  },
  videoGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    justifyContent: "space-between",
  },
  videoTile: {
    width: "48%",
    borderRadius: 16,
    backgroundColor: "#F8FAFC",
    overflow: "hidden",
    marginBottom: 14,
    borderWidth: 1,
    borderColor: "#E9D5FF",
  },
  videoThumb: {
    width: "100%",
    height: 146,
    backgroundColor: "#111827",
    position: "relative",
  },
  videoThumbVideo: {
    width: "100%",
    height: "100%",
  },
  videoThumbShade: {
    ...StyleSheet.absoluteFillObject,
    backgroundColor: "rgba(0,0,0,0.18)",
  },
  videoPlayBubble: {
    position: "absolute",
    left: "50%",
    top: "50%",
    width: 44,
    height: 44,
    marginLeft: -22,
    marginTop: -22,
    borderRadius: 18,
    backgroundColor: "rgba(85,35,210,0.92)",
    alignItems: "center",
    justifyContent: "center",
  },
  videoTileTitle: {
    color: "#071846",
    fontSize: 13,
    lineHeight: 18,
    fontWeight: "900",
    padding: 10,
  },
  vlogCard: {
    backgroundColor: "#FFFFFF",
    borderRadius: 18,
    overflow: "hidden",
    borderWidth: 1,
    borderColor: "#E9D5FF",
    shadowColor: "#5523D2",
    shadowOpacity: 0.08,
    shadowRadius: 12,
    shadowOffset: { width: 0, height: 6 },
    elevation: 3,
  },
  vlogVideoWrap: {
    width: "100%",
    aspectRatio: 16 / 9,
    backgroundColor: "#111827",
  },
  vlogVideo: {
    width: "100%",
    height: "100%",
  },
  vlogInfoRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 11,
    padding: 13,
    backgroundColor: "#FBF9FF",
  },
  vlogPlayBadge: {
    width: 36,
    height: 36,
    borderRadius: 14,
    backgroundColor: "#5523D2",
    alignItems: "center",
    justifyContent: "center",
  },
  vlogInfoCopy: {
    flex: 1,
    minWidth: 0,
  },
  vlogTitle: {
    color: "#111827",
    fontSize: 15,
    lineHeight: 20,
    fontWeight: "900",
  },
  vlogSubtitle: {
    color: "#7C3AED",
    fontSize: 12,
    fontWeight: "800",
    marginTop: 2,
  },
  vlogOpenButton: {
    width: 36,
    height: 36,
    borderRadius: 14,
    backgroundColor: "#F5F3FF",
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 1,
    borderColor: "#E9D5FF",
  },
  newsList: {
    gap: 12,
  },
  newsSummaryCard: {
    minHeight: 82,
    borderRadius: 16,
    backgroundColor: "#5523D2",
    padding: 14,
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    shadowColor: "#5523D2",
    shadowOpacity: 0.16,
    shadowRadius: 12,
    shadowOffset: { width: 0, height: 6 },
    elevation: 4,
  },
  newsSummaryIcon: {
    width: 46,
    height: 46,
    borderRadius: 16,
    backgroundColor: "rgba(255,255,255,0.18)",
    alignItems: "center",
    justifyContent: "center",
  },
  newsSummaryCopy: {
    flex: 1,
  },
  newsSummaryTitle: {
    color: "#FFFFFF",
    fontSize: 18,
    fontWeight: "900",
  },
  newsSummaryText: {
    color: "#EDE9FE",
    fontSize: 12,
    lineHeight: 18,
    fontWeight: "800",
    marginTop: 2,
  },
  newsCard: {
    backgroundColor: "#FFFFFF",
    borderRadius: 16,
    padding: 14,
    borderWidth: 1,
    borderColor: "#E9D5FF",
    shadowColor: "#5523D2",
    shadowOpacity: 0.07,
    shadowRadius: 10,
    shadowOffset: { width: 0, height: 5 },
    elevation: 2,
  },
  newsCardTop: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
  },
  newsImage: {
    width: 70,
    height: 70,
    borderRadius: 14,
    backgroundColor: "#EDE9FE",
  },
  newsImageFallback: {
    width: 70,
    height: 70,
    borderRadius: 14,
    backgroundColor: "#F5F3FF",
    alignItems: "center",
    justifyContent: "center",
  },
  newsTitleWrap: {
    flex: 1,
    minWidth: 0,
  },
  newsDate: {
    color: "#7C3AED",
    fontSize: 11,
    fontWeight: "900",
    textTransform: "uppercase",
  },
  newsTitle: {
    color: "#111827",
    fontSize: 16,
    lineHeight: 21,
    fontWeight: "900",
    marginTop: 3,
  },
  newsMessage: {
    color: "#475467",
    fontSize: 13,
    lineHeight: 21,
    fontWeight: "700",
    marginTop: 10,
  },
  newsActionRow: {
    alignSelf: "flex-start",
    minHeight: 30,
    borderRadius: 15,
    backgroundColor: "#F5F3FF",
    paddingHorizontal: 11,
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    marginTop: 12,
  },
  newsActionText: {
    color: "#5523D2",
    fontSize: 11,
    fontWeight: "900",
  },
  newsDetailCard: {
    backgroundColor: "#FFFFFF",
    borderRadius: 24,
    padding: 12,
    borderWidth: 1,
    borderColor: "#E5E7EB",
    shadowColor: "#111827",
    shadowOpacity: 0.12,
    shadowRadius: 20,
    shadowOffset: { width: 0, height: 10 },
    elevation: 6,
  },
  newsDetailHero: {
    minHeight: 214,
    borderRadius: 22,
    overflow: "hidden",
    backgroundColor: "#1E1635",
    marginBottom: 14,
  },
  newsDetailImageWrap: {
    width: "100%",
    height: 214,
  },
  newsDetailImage: {
    width: "100%",
    height: "100%",
    backgroundColor: "#EDE9FE",
  },
  newsDetailHeroFallback: {
    width: "100%",
    height: 214,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#5523D2",
  },
  newsDetailHeroOverlay: {
    position: "absolute",
    left: 14,
    right: 14,
    bottom: 14,
    flexDirection: "row",
    alignItems: "center",
  },
  newsDetailCategoryPill: {
    minHeight: 32,
    borderRadius: 16,
    paddingHorizontal: 12,
    backgroundColor: "rgba(17, 24, 39, 0.78)",
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  newsDetailCategoryText: {
    color: "#FFFFFF",
    fontSize: 11,
    fontWeight: "900",
    textTransform: "uppercase",
  },
  newsDetailMetaRow: {
    flexDirection: "row",
    alignItems: "center",
    flexWrap: "wrap",
    gap: 8,
    marginHorizontal: 4,
    marginBottom: 12,
  },
  newsDetailSourcePill: {
    maxWidth: "62%",
    minHeight: 34,
    borderRadius: 17,
    backgroundColor: "#F4F0FF",
    paddingHorizontal: 12,
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  newsDetailSource: {
    color: "#5523D2",
    fontSize: 12,
    fontWeight: "900",
  },
  newsDetailDatePill: {
    minHeight: 34,
    borderRadius: 17,
    backgroundColor: "#F3F4F6",
    paddingHorizontal: 12,
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  newsDetailDate: {
    color: "#6B7280",
    fontSize: 12,
    fontWeight: "900",
  },
  newsDetailTitle: {
    color: "#111827",
    fontSize: 24,
    lineHeight: 32,
    fontWeight: "900",
    marginHorizontal: 4,
  },
  newsDetailMessageBox: {
    borderRadius: 20,
    backgroundColor: "#FAFAFA",
    borderWidth: 1,
    borderColor: "#E5E7EB",
    padding: 16,
    marginTop: 16,
  },
  newsDetailMessage: {
    color: "#374151",
    fontSize: 15,
    lineHeight: 25,
    fontWeight: "600",
  },
  messageLink: {
    color: "#5523D2",
    fontSize: 14,
    lineHeight: 23,
    fontWeight: "900",
    textDecorationLine: "underline",
  },
  newsDetailActionBar: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    marginTop: 16,
  },
  newsDetailPrimaryAction: {
    flex: 1,
    minHeight: 50,
    borderRadius: 18,
    backgroundColor: "#5523D2",
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
  },
  newsDetailPrimaryText: {
    color: "#FFFFFF",
    fontSize: 13,
    fontWeight: "900",
  },
  newsDetailSecondaryAction: {
    minWidth: 96,
    minHeight: 50,
    borderRadius: 18,
    backgroundColor: "#F4F0FF",
    borderWidth: 1,
    borderColor: "#E9D5FF",
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 7,
  },
  newsDetailSecondaryText: {
    color: "#5523D2",
    fontSize: 13,
    fontWeight: "900",
  },
  calendarShell: {
    backgroundColor: "#FFFFFF",
    borderRadius: 18,
    padding: 14,
    borderWidth: 1,
    borderColor: "#E9D5FF",
    shadowColor: "#5523D2",
    shadowOpacity: 0.08,
    shadowRadius: 12,
    shadowOffset: { width: 0, height: 6 },
    elevation: 3,
  },
  calendarTopbar: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: 14,
  },
  calendarMonth: {
    color: "#111827",
    fontSize: 21,
    fontWeight: "900",
  },
  calendarSub: {
    color: "#7C3AED",
    fontSize: 12,
    fontWeight: "800",
    marginTop: 2,
  },
  calendarActions: {
    flexDirection: "row",
    gap: 8,
  },
  calendarIconButton: {
    width: 38,
    height: 38,
    borderRadius: 14,
    backgroundColor: "#F5F3FF",
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 1,
    borderColor: "#E9D5FF",
  },
  segmented: {
    flexDirection: "row",
    backgroundColor: "#F5F3FF",
    borderRadius: 14,
    padding: 4,
    marginBottom: 14,
  },
  segment: {
    flex: 1,
    minHeight: 38,
    borderRadius: 11,
    alignItems: "center",
    justifyContent: "center",
  },
  segmentActive: {
    backgroundColor: "#5523D2",
  },
  segmentText: {
    color: "#6B7280",
    fontSize: 13,
    fontWeight: "900",
  },
  segmentTextActive: {
    color: "#FFFFFF",
  },
  weekRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    marginBottom: 8,
  },
  weekDay: {
    width: `${100 / 7}%`,
    textAlign: "center",
    color: "#7C3AED",
    fontSize: 12,
    fontWeight: "900",
  },
  monthGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
  },
  monthCell: {
    width: `${100 / 7}%`,
    aspectRatio: 1,
    alignItems: "center",
    justifyContent: "center",
    borderRadius: 12,
  },
  monthCellHasEvent: {
    backgroundColor: "#DCFCE7",
    borderWidth: 1,
    borderColor: "#22C55E",
  },
  monthCellToday: {
    backgroundColor: "#1674E8",
    borderWidth: 1,
    borderColor: "#1674E8",
    borderRadius: 14,
  },
  monthCellActive: {
    backgroundColor: "#16A34A",
  },
  monthCellText: {
    color: "#111827",
    fontSize: 14,
    fontWeight: "900",
  },
  monthCellEventText: {
    color: "#15803D",
  },
  monthCellTextActive: {
    color: "#FFFFFF",
  },
  monthEventCount: {
    minWidth: 16,
    height: 16,
    borderRadius: 8,
    backgroundColor: "#22C55E",
    alignItems: "center",
    justifyContent: "center",
    marginTop: 3,
    paddingHorizontal: 4,
  },
  monthEventCountActive: {
    backgroundColor: "#FFFFFF",
  },
  monthEventCountText: {
    color: "#FFFFFF",
    fontSize: 9,
    fontWeight: "900",
    lineHeight: 12,
  },
  monthEventCountTextActive: {
    color: "#15803D",
  },
  todayCellText: {
    color: "#FFFFFF",
  },
  eventDot: {
    width: 5,
    height: 5,
    borderRadius: 3,
    backgroundColor: "#16A34A",
    marginTop: 4,
  },
  dayPanel: {
    gap: 13,
  },
  dayDateRail: {
    gap: 9,
    paddingRight: 4,
    paddingBottom: 2,
  },
  dayDateChip: {
    width: 82,
    minHeight: 88,
    borderRadius: 16,
    backgroundColor: "#FFFFFF",
    borderWidth: 1,
    borderColor: "#E9D5FF",
    padding: 10,
    justifyContent: "center",
  },
  dayDateChipHasEvent: {
    borderColor: "#22C55E",
    backgroundColor: "#DCFCE7",
  },
  dayDateChipToday: {
    backgroundColor: "#1674E8",
    borderColor: "#1674E8",
    shadowColor: "#1674E8",
    shadowOpacity: 0.22,
    shadowRadius: 10,
    shadowOffset: { width: 0, height: 5 },
    elevation: 4,
  },
  dayDateChipActive: {
    backgroundColor: "#16A34A",
    borderColor: "#16A34A",
  },
  dayDateWeek: {
    color: "#667085",
    fontSize: 11,
    fontWeight: "900",
    textTransform: "uppercase",
  },
  dayDateNumber: {
    color: "#071846",
    fontSize: 24,
    fontWeight: "900",
    marginTop: 2,
  },
  dayDateNumberHasEvent: {
    color: "#15803D",
  },
  dayDateEventName: {
    color: "#15803D",
    fontSize: 10.5,
    lineHeight: 14,
    fontWeight: "900",
    marginTop: 4,
  },
  dayDateEmptyName: {
    color: "#98A2B3",
    fontSize: 10,
    lineHeight: 14,
    fontWeight: "700",
    marginTop: 4,
  },
  dayDateTextActive: {
    color: "#FFFFFF",
  },
  dayPanelTitle: {
    color: "#111827",
    fontSize: 17,
    fontWeight: "900",
    marginBottom: 2,
  },
  dayEventCard: {
    backgroundColor: "#FBF9FF",
    borderRadius: 16,
    padding: 12,
    borderWidth: 1,
    borderColor: "#E9D5FF",
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
  },
  dayEventTime: {
    width: 72,
    minHeight: 58,
    borderRadius: 14,
    backgroundColor: "#F5F3FF",
    alignItems: "center",
    justifyContent: "center",
    paddingVertical: 8,
  },
  dayEventTimeText: {
    color: "#5523D2",
    fontSize: 12,
    fontWeight: "900",
    textAlign: "center",
  },
  dayEventCopy: {
    flex: 1,
  },
  dayEventTitle: {
    color: "#111827",
    fontSize: 15,
    fontWeight: "900",
  },
  dayEventMessage: {
    color: "#475467",
    fontSize: 12,
    lineHeight: 19,
    fontWeight: "700",
    marginTop: 4,
  },
  eventPageCard: {
    backgroundColor: "#F8FAFC",
    borderRadius: 8,
    padding: 16,
    borderWidth: 1,
    borderColor: "#EEF2F7",
  },
  eventPageBack: {
    alignSelf: "flex-start",
    minHeight: 38,
    borderRadius: 8,
    backgroundColor: "#F5F3FF",
    paddingHorizontal: 12,
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    marginBottom: 16,
  },
  eventPageBackText: {
    color: "#5523D2",
    fontSize: 12,
    fontWeight: "900",
  },
  eventPageDateBox: {
    width: 82,
    height: 82,
    borderRadius: 8,
    backgroundColor: "#EAF3FF",
    alignItems: "center",
    justifyContent: "center",
    marginBottom: 14,
  },
  eventPageDay: {
    color: "#1674E8",
    fontSize: 32,
    fontWeight: "900",
  },
  eventPageMonth: {
    color: "#071846",
    fontSize: 12,
    fontWeight: "900",
    textTransform: "uppercase",
  },
  eventPageTitle: {
    color: "#071846",
    fontSize: 24,
    lineHeight: 31,
    fontWeight: "900",
    marginBottom: 14,
  },
  eventInfoGrid: {
    gap: 10,
    marginBottom: 14,
  },
  eventInfoItem: {
    minHeight: 58,
    borderRadius: 8,
    backgroundColor: "#FFFFFF",
    borderWidth: 1,
    borderColor: "#E5E7EB",
    padding: 12,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  },
  eventInfoCopy: {
    flex: 1,
  },
  eventInfoLabel: {
    color: "#667085",
    fontSize: 11,
    fontWeight: "900",
    textTransform: "uppercase",
  },
  eventInfoValue: {
    color: "#071846",
    fontSize: 14,
    fontWeight: "900",
    marginTop: 3,
  },
  eventMessageBox: {
    borderRadius: 8,
    backgroundColor: "#FFFFFF",
    borderWidth: 1,
    borderColor: "#E5E7EB",
    padding: 12,
  },
  eventPageMessage: {
    color: "#475467",
    fontSize: 14,
    lineHeight: 22,
    fontWeight: "700",
    marginTop: 6,
  },
  referralForm: {
    backgroundColor: "#F8FAFC",
    borderRadius: 8,
    padding: 16,
    borderWidth: 1,
    borderColor: "#EEF2F7",
    gap: 14,
  },
  referralReward: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    backgroundColor: "#F5F3FF",
    borderWidth: 1,
    borderColor: "#E9D5FF",
    borderRadius: 8,
    padding: 13,
  },
  referralRewardTitle: {
    color: "#5523D2",
    fontSize: 14,
    fontWeight: "900",
  },
  referralRewardText: {
    color: "#475467",
    fontSize: 12,
    lineHeight: 18,
    fontWeight: "700",
    marginTop: 2,
  },
  inputWrap: {
    gap: 7,
  },
  inputLabel: {
    color: "#071846",
    fontSize: 13,
    fontWeight: "900",
  },
  referralInput: {
    minHeight: 50,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: "#D0D5DD",
    backgroundColor: "#FFFFFF",
    paddingHorizontal: 14,
    color: "#101828",
    fontSize: 15,
    fontWeight: "700",
  },
  referralPickerWrap: {
    minHeight: 50,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: "#D0D5DD",
    backgroundColor: "#FFFFFF",
    overflow: "hidden",
    justifyContent: "center",
  },
  referralPicker: {
    minHeight: 50,
    color: "#101828",
    backgroundColor: "#FFFFFF",
  },
  formMessage: {
    fontSize: 13,
    lineHeight: 19,
    fontWeight: "800",
  },
  formMessageSuccess: {
    color: "#15803D",
  },
  formMessageError: {
    color: "#DC2626",
  },
  submitButton: {
    minHeight: 52,
    borderRadius: 8,
    backgroundColor: "#5523D2",
    alignItems: "center",
    justifyContent: "center",
    flexDirection: "row",
    gap: 10,
  },
  submitButtonDisabled: {
    opacity: 0.72,
  },
  submitButtonText: {
    color: "#FFFFFF",
    fontSize: 15,
    fontWeight: "900",
  },
  practiceList: {
    gap: 14,
  },
  practiceHero: {
    minHeight: 104,
    borderRadius: 18,
    backgroundColor: "#5523D2",
    padding: 14,
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    shadowColor: "#5523D2",
    shadowOpacity: 0.18,
    shadowRadius: 14,
    shadowOffset: { width: 0, height: 8 },
    elevation: 5,
  },
  practiceHeroIcon: {
    width: 48,
    height: 48,
    borderRadius: 16,
    backgroundColor: "rgba(255,255,255,0.18)",
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.24)",
    alignItems: "center",
    justifyContent: "center",
  },
  practiceHeroCopy: {
    flex: 1,
  },
  practiceHeroTitle: {
    color: "#FFFFFF",
    fontSize: 18,
    fontWeight: "900",
  },
  practiceHeroText: {
    color: "#EDE9FE",
    fontSize: 12,
    lineHeight: 18,
    fontWeight: "800",
    marginTop: 4,
  },
  practiceHeroCount: {
    width: 58,
    height: 58,
    borderRadius: 18,
    backgroundColor: "#FFFFFF",
    alignItems: "center",
    justifyContent: "center",
  },
  practiceHeroCountValue: {
    color: "#5523D2",
    fontSize: 21,
    fontWeight: "900",
  },
  practiceHeroCountLabel: {
    color: "#667085",
    fontSize: 10,
    fontWeight: "900",
    marginTop: 1,
  },
  practiceCard: {
    backgroundColor: "#FFFFFF",
    borderRadius: 20,
    borderWidth: 1,
    borderColor: "#E9D5FF",
    padding: 16,
    gap: 12,
    shadowColor: "#5523D2",
    shadowOpacity: 0.09,
    shadowRadius: 12,
    shadowOffset: { width: 0, height: 6 },
    elevation: 3,
  },
  practiceCardLocked: {
    borderColor: "#C9B28A",
    backgroundColor: "#FFFCF6",
  },
  practiceHeader: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 12,
  },
  practiceIcon: {
    width: 48,
    height: 48,
    borderRadius: 16,
    backgroundColor: "#F5F3FF",
    alignItems: "center",
    justifyContent: "center",
  },
  practiceTitleWrap: {
    flex: 1,
  },
  practiceTitle: {
    color: "#071846",
    fontSize: 17,
    lineHeight: 23,
    fontWeight: "900",
  },
  practiceSubRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    alignItems: "center",
    gap: 7,
    marginTop: 7,
  },
  practiceCategory: {
    color: "#5523D2",
    backgroundColor: "#F5F3FF",
    borderRadius: 12,
    overflow: "hidden",
    paddingHorizontal: 9,
    paddingVertical: 4,
    fontSize: 11,
    fontWeight: "900",
  },
  practiceStatus: {
    borderRadius: 12,
    overflow: "hidden",
    paddingHorizontal: 9,
    paddingVertical: 4,
    fontSize: 11,
    fontWeight: "900",
    textTransform: "uppercase",
  },
  practiceStatusReady: {
    color: "#15803D",
    backgroundColor: "#ECFDF3",
  },
  practiceStatusLocked: {
    color: "#667085",
    backgroundColor: "#F2F4F7",
  },
  practiceDescription: {
    color: "#475467",
    fontSize: 13,
    lineHeight: 19,
    fontWeight: "700",
  },
  practiceMetaGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
  },
  practiceMeta: {
    backgroundColor: "#FBF9FF",
    borderWidth: 1,
    borderColor: "#E9D5FF",
    borderRadius: 13,
    paddingHorizontal: 10,
    paddingVertical: 7,
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
  },
  practiceMetaText: {
    color: "#4C1D95",
    fontSize: 12,
    fontWeight: "900",
  },
  practicePassText: {
    color: "#15803D",
  },
  practiceScore: {
    color: "#5523D2",
    fontSize: 12,
    fontWeight: "900",
  },
  practiceQuestionList: {
    gap: 10,
    marginTop: 4,
  },
  practiceQuestionCard: {
    backgroundColor: "#F8FAFC",
    borderRadius: 8,
    borderWidth: 1,
    borderColor: "#E5E7EB",
    padding: 12,
    gap: 9,
  },
  practiceQuestionText: {
    color: "#071846",
    fontSize: 13,
    lineHeight: 20,
    fontWeight: "900",
  },
  practiceOptionList: {
    gap: 7,
  },
  practiceOptionRow: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 8,
    backgroundColor: "#FFFFFF",
    borderRadius: 8,
    padding: 9,
  },
  practiceOptionKey: {
    width: 22,
    height: 22,
    borderRadius: 11,
    backgroundColor: "#DCFCE7",
    color: "#15803D",
    fontSize: 11,
    lineHeight: 22,
    fontWeight: "900",
    textAlign: "center",
  },
  practiceOptionText: {
    flex: 1,
    color: "#344054",
    fontSize: 12,
    lineHeight: 18,
    fontWeight: "700",
  },
  practiceStartButton: {
    alignSelf: "stretch",
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 10,
    backgroundColor: "#5523D2",
    borderRadius: 16,
    paddingLeft: 16,
    paddingRight: 8,
    paddingVertical: 9,
  },
  practiceStartButtonDisabled: {
    backgroundColor: "#98A2B3",
  },
  practiceStartText: {
    color: "#FFFFFF",
    fontSize: 14,
    fontWeight: "900",
  },
  practiceStartIcon: {
    width: 34,
    height: 34,
    borderRadius: 17,
    backgroundColor: "#FFFFFF",
    alignItems: "center",
    justifyContent: "center",
  },

  announcementTabs: {
    flexDirection: "row",
    backgroundColor: "#F5F3FF",
    borderRadius: 8,
    padding: 4,
    marginBottom: 14,
  },
  announcementTab: {
    flex: 1,
    minHeight: 42,
    borderRadius: 6,
    alignItems: "center",
    justifyContent: "center",
    flexDirection: "row",
    gap: 6,
  },
  announcementTabActive: {
    backgroundColor: "#5523D2",
  },
  announcementTabText: {
    color: "#4B5563",
    fontSize: 12,
    fontWeight: "900",
  },
  announcementTabTextActive: {
    color: "#FFFFFF",
  },
  announcementCount: {
    minWidth: 20,
    height: 20,
    borderRadius: 10,
    backgroundColor: "#E5E7EB",
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 5,
  },
  announcementCountActive: {
    backgroundColor: "#FFFFFF",
  },
  announcementCountText: {
    color: "#4B5563",
    fontSize: 11,
    fontWeight: "900",
  },
  announcementCountTextActive: {
    color: "#5523D2",
  },
  announcementList: {
    gap: 12,
  },
  announcementCard: {
    backgroundColor: "#FFFFFF",
    borderRadius: 8,
    borderWidth: 1,
    borderColor: "#E9D5FF",
    padding: 14,
    shadowColor: "#5523D2",
    shadowOpacity: 0.08,
    shadowRadius: 10,
    shadowOffset: { width: 0, height: 5 },
    elevation: 3,
  },
  announcementCardTop: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    marginBottom: 10,
  },
  announcementIconBadge: {
    width: 36,
    height: 36,
    borderRadius: 8,
    backgroundColor: "#5523D2",
    alignItems: "center",
    justifyContent: "center",
  },
  announcementTitleWrap: {
    flex: 1,
    minWidth: 0,
  },
  announcementDate: {
    color: "#7C3AED",
    fontSize: 11,
    fontWeight: "900",
    textTransform: "uppercase",
  },
  announcementTitle: {
    color: "#111827",
    fontSize: 16,
    lineHeight: 21,
    fontWeight: "900",
  },
  announcementSourcePill: {
    color: "#5523D2",
    backgroundColor: "#F5F3FF",
    borderRadius: 6,
    paddingHorizontal: 9,
    paddingVertical: 4,
    fontSize: 11,
    fontWeight: "900",
  },
  announcementMessage: {
    color: "#374151",
    fontSize: 13,
    lineHeight: 19,
    fontWeight: "600",
  },
  announcementMetaRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    marginTop: 12,
    paddingTop: 10,
    borderTopWidth: 1,
    borderTopColor: "#F3E8FF",
  },
  announcementMetaText: {
    color: "#5523D2",
    fontSize: 12,
    fontWeight: "900",
  },
  placeholderBox: {
    minHeight: 160,
    borderRadius: 8,
    backgroundColor: "#F8FAFC",
    alignItems: "center",
    justifyContent: "center",
    padding: 24,
  },
  placeholderText: {
    color: "#667085",
    fontSize: 15,
    fontWeight: "800",
    textAlign: "center",
  },
  statusRow: {
    minHeight: 90,
    borderRadius: 8,
    backgroundColor: "#F8FAFC",
    alignItems: "center",
    justifyContent: "center",
    flexDirection: "row",
    gap: 10,
  },
  statusText: {
    color: "#667085",
    fontSize: 14,
    fontWeight: "700",
  },
});
import { showPracticeSkillset } from "@/constants/features";
