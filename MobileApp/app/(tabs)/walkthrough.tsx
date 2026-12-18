import AsyncStorage from "@react-native-async-storage/async-storage";
import { Ionicons } from "@expo/vector-icons";
import { useRouter } from "expo-router";
import { useEffect, useRef, useState } from "react";
import { Animated, Image, Pressable, ScrollView, StyleSheet, Text, View, useWindowDimensions } from "react-native";

const appLogo = require("../../assets/images/icon.png");
const slides = [
  { caption: "Everything you need to grow, in one place.", image: require("../../assets/images/walkthrough-home.jpg") },
  { caption: "Find your way around IIE Pulse.", image: require("../../assets/images/walkthrough-menu.jpg") },
  { caption: "Practice. Learn from every answer. Keep going.", image: require("../../assets/images/walkthrough-skillset.jpg") },
];

export default function Walkthrough() {
  const router = useRouter();
  const scrollRef = useRef<ScrollView>(null);
  const introOpacity = useRef(new Animated.Value(0)).current;
  const introScale = useRef(new Animated.Value(0.82)).current;
  const { width, height } = useWindowDimensions();
  const [carouselSize, setCarouselSize] = useState({ width, height: Math.max(1, height - 180) });
  const pageWidth = carouselSize.width;
  const [intro, setIntro] = useState(true);
  const [page, setPage] = useState(0);
  const [leaving, setLeaving] = useState(false);

  useEffect(() => {
    Animated.parallel([
      Animated.timing(introOpacity, { toValue: 1, duration: 700, useNativeDriver: true }),
      Animated.spring(introScale, { toValue: 1, friction: 6, tension: 70, useNativeDriver: true }),
    ]).start();
    const timer = setTimeout(() => setIntro(false), 1700);
    return () => clearTimeout(timer);
  }, [introOpacity, introScale]);

  const finish = async () => {
    if (leaving) return;
    setLeaving(true);
    await AsyncStorage.setItem("iie_walkthrough_seen_v5", "1");
    router.replace({ pathname: "/loginform", params: { fromWalkthrough: "1" } } as any);
  };

  const moveTo = (index: number) => {
    scrollRef.current?.scrollTo({ x: index * pageWidth, animated: true });
    setPage(index);
  };

  if (intro) {
    return <View style={styles.intro}>
      <Animated.Image source={appLogo} resizeMode="contain" style={[styles.logo, { opacity: introOpacity, transform: [{ scale: introScale }] }]} />
      <Animated.Text style={[styles.tagline, { opacity: introOpacity }]}>Learn. Track. Assess. Succeed.</Animated.Text>
    </View>;
  }

  return <View style={styles.screen}>
    <ScrollView ref={scrollRef} horizontal pagingEnabled showsHorizontalScrollIndicator={false}
      onLayout={event => {
        const { width: layoutWidth, height: layoutHeight } = event.nativeEvent.layout;
        if (layoutWidth > 0 && layoutHeight > 0) {
          setCarouselSize(current => current.width === layoutWidth && current.height === layoutHeight ? current : { width: layoutWidth, height: layoutHeight });
        }
      }}
      onMomentumScrollEnd={event => setPage(Math.min(slides.length - 1, Math.round(event.nativeEvent.contentOffset.x / pageWidth)))} style={styles.carousel}>
      {slides.map((slide, index) => {
        const asset = Image.resolveAssetSource(slide.image);
        const scale = Math.min(Math.max(1, pageWidth - 56) / asset.width, Math.max(1, carouselSize.height - 72) / asset.height);
        return <View key={slide.caption} style={[styles.slide, { width: pageWidth }]}>
        <Image source={slide.image} resizeMode="contain" style={{ width: asset.width * scale, height: asset.height * scale }} accessibilityLabel={`IIE Pulse app preview ${index + 1}`} />
        <View style={styles.scrim} />
      </View>})}
    </ScrollView>
    <View style={styles.topRow} pointerEvents="box-none">
      <Text style={styles.step}>{String(page + 1).padStart(2, "0")} / 03</Text>
      <Pressable accessibilityRole="button" accessibilityLabel="Skip walkthrough" onPress={finish} disabled={leaving} style={styles.skip}><Text style={styles.skipText}>Skip</Text></Pressable>
    </View>
    <View style={styles.footer}>
      <Text style={styles.caption}>{slides[page].caption}</Text>
      <View style={styles.dots} accessibilityLabel={`Walkthrough step ${page + 1} of ${slides.length}`}>
        {slides.map((slide, index) => <View key={slide.caption} style={[styles.dot, index === page && styles.activeDot]} />)}
      </View>
      <View style={styles.actions}>
        <Pressable accessibilityRole="button" accessibilityLabel="Previous screen" disabled={page === 0} onPress={() => moveTo(page - 1)} style={[styles.back, page === 0 && styles.backDisabled]}><Ionicons name="arrow-back" size={21} color="#fff" /></Pressable>
        <Pressable accessibilityRole="button" accessibilityLabel={page === slides.length - 1 ? "Continue to login" : "Next screen"} disabled={leaving} onPress={() => page === slides.length - 1 ? finish() : moveTo(page + 1)} style={styles.next}>
          <Text style={styles.nextText}>{page === slides.length - 1 ? "Continue to login" : "Next"}</Text><Ionicons name="arrow-forward" size={20} color="#fff" />
        </Pressable>
      </View>
    </View>
  </View>;
}

const styles = StyleSheet.create({
  intro: { flex: 1, backgroundColor: "#f5f3ff", alignItems: "center", justifyContent: "center", gap: 18 },
  logo: { width: 164, height: 164, borderRadius: 8 },
  tagline: { fontSize: 15, fontWeight: "700", color: "#24134f" },
  screen: { flex: 1, backgroundColor: "#130d25" },
  carousel: { flex: 1 },
  slide: { flex: 1, overflow: "hidden", backgroundColor: "#130d25", alignItems: "center", justifyContent: "center" },
  scrim: { ...StyleSheet.absoluteFillObject, backgroundColor: "rgba(15, 8, 32, 0.18)" },
  topRow: { position: "absolute", left: 0, right: 0, top: 0, paddingHorizontal: 22, paddingTop: 4, backgroundColor: "rgba(19, 13, 37, 0.88)", flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  step: { color: "#fff", fontSize: 13, fontWeight: "800" },
  skip: { minHeight: 42, paddingHorizontal: 12, alignItems: "center", justifyContent: "center" },
  skipText: { color: "#fff", fontSize: 15, fontWeight: "700" },
  caption: { color: "#fff", fontSize: 18, lineHeight: 24, fontWeight: "700", textAlign: "center", minHeight: 48, textAlignVertical: "center" },
  footer: { paddingHorizontal: 22, paddingTop: 12, paddingBottom: 20, backgroundColor: "#130d25" },
  dots: { flexDirection: "row", justifyContent: "center", alignItems: "center", gap: 8, height: 20, marginBottom: 12 },
  dot: { width: 7, height: 7, borderRadius: 4, backgroundColor: "#6b5d86" },
  activeDot: { width: 24, backgroundColor: "#bba6ff" },
  actions: { flexDirection: "row", alignItems: "center", gap: 12 },
  back: { width: 52, height: 52, borderWidth: 1, borderColor: "#66567e", borderRadius: 6, alignItems: "center", justifyContent: "center" },
  backDisabled: { opacity: 0.35 },
  next: { flex: 1, height: 52, borderRadius: 6, backgroundColor: "#5523d2", flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 10 },
  nextText: { color: "#fff", fontSize: 16, fontWeight: "800" },
});
