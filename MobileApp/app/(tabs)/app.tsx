import { Redirect, router, useLocalSearchParams } from "expo-router";
import { showPracticeSkillset } from "@/constants/features";
import AsyncStorage from "@react-native-async-storage/async-storage";
import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ActivityIndicator,
  Animated,
  Alert,
  BackHandler,
  Linking,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  useColorScheme,
  View,
} from "react-native";
import * as DocumentPicker from "expo-document-picker";
import { Ionicons } from "@expo/vector-icons";
import api from "@/services/api";
import { practiceIsLocked, practiceTimeLeft } from "@/services/practiceLimit";
import { SkillsetEnergyGauge } from "@/components/skillset-energy-gauge";

type QuizQuestion = {
  id: number;
  question_text: string;
  option_a: string;
  option_b: string;
  option_c?: string;
  option_d?: string;
  correct_answer?: string;
  explanation?: string;
  options?: { key: string; text: string }[];
  marks?: number;
};

type QuizItem = {
  id: number;
  title: string;
  description?: string;
  total_questions: number;
  total_marks: number;
  duration_minutes: number;
  passing_marks: number;
  max_attempts?: number;
  user_attempts?: number;
  best_score?: number | null;
  questions: QuizQuestion[];
  practice_token?: string;
  test_type?: string;
  creation_method?: string;
  instructions?: string;
  question_paper_url?: string | null;
};

type QuizResult = {
  attempt_id?: number;
  score: number;
  total_marks: number;
  percentage: number;
  is_passed: boolean;
  correct_count: number;
  wrong_count?: number;
  attempted_count?: number;
  total_questions: number;
  explanations?: Record<string, string>;
};

type QuizMode = "practice" | "excel" | "assigned-test";
const PUBLIC_PRACTICE_RESULTS_KEY = "public_practice_results";

export default function App() {
  const { mode } = useLocalSearchParams();
  if (!showPracticeSkillset && [mode].flat().includes("practice")) return <Redirect href="/welcome" />;
  if ([mode].flat().includes("practice")) return <PracticeStreamScreen />;
  return <AttemptScreen />;
}

type StreamQuestion = QuizQuestion & { selected_answer?: string };
type StreamState = {
  question: StreamQuestion | null; correct_count: number; wrong_count: number;
  retry_correct_count: number; retry_wrong_count: number; percentage: number;
  final_percentage: number; phase: "primary" | "retry" | "completed";
  can_end: boolean; can_finish_retry: boolean; has_retry: boolean;
  locked: boolean; unlock_at: string | null; questions_remaining: number | null;
  stars: number; can_retake: boolean;
};
type StreamReview = {
  question_text: string; option_a: string; option_b: string; option_c: string; option_d: string;
  selected_answer: string; retry_selected: string; correct_answer: string; explanation: string; is_correct: boolean;
};
type StreamResult = { results: StreamReview[]; next_page: number | null };

function PracticeStreamScreen() {
  const { quizId } = useLocalSearchParams<{ quizId?: string }>();
  const day = Number(quizId) || 1;
  const isDark = useColorScheme() === "dark";
  const colors = isDark ? {
    page: "#111713", surface: "#1D2921", option: "#28342B", review: "#202329",
    text: "#FFFFFF", muted: "#D3D8DF", accent: "#BDE7A7", link: "#D7C5FF", border: "#6A805F",
    good: "#A8F5BF", goodBg: "#1F4631", goodBorder: "#428F61",
    bad: "#FFC1BF", badBg: "#482B30", badBorder: "#A05258",
    warning: "#F5DBA5", warningBg: "#302920", warningText: "#E7DDCE",
  } : {
    page: "#F5F7F4", surface: "#FFFFFF", option: "#FFFFFF", review: "#FFFFFF",
    text: "#172A21", muted: "#526458", accent: "#206343", link: "#5631A5", border: "#CBD9CD",
    good: "#17633F", goodBg: "#E6F5EB", goodBorder: "#95CBA8",
    bad: "#A5373C", badBg: "#FDECEE", badBorder: "#E1A4A8",
    warning: "#704C1B", warningBg: "#FFF5E3", warningText: "#604F37",
  };
  const [state, setState] = useState<StreamState | null>(null);
  const [result, setResult] = useState<StreamResult | null>(null);
  const [busy, setBusy] = useState(true);
  const [resultLoading, setResultLoading] = useState(false);
  const [error, setError] = useState("");
  const [now, setNow] = useState(Date.now());
  const [starCelebration, setStarCelebration] = useState(0);
  const starMotion = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    if (!starCelebration) return;
    starMotion.setValue(0);
    const animation = Animated.timing(starMotion, { toValue: 1, duration: 5000, useNativeDriver: true });
    animation.start(({ finished }) => { if (finished) setStarCelebration(0); });
    return () => animation.stop();
  }, [starCelebration, starMotion]);
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer); }, []);
  const loadResult = async (page = 1) => {
    setResultLoading(true);
    try {
      const guest = JSON.parse(await AsyncStorage.getItem("guest_session") || "null");
      const response = await api.get("/quiz/practice/result/", { params: { page, day, ...(guest?.public_session ? { public_session: guest.public_session } : {}) } });
      setResult(current => page > 1 && current
        ? { ...response.data, results: [...current.results, ...response.data.results] }
        : response.data);
    } catch (err: any) { setError(err?.response?.data?.error || "Could not load results."); }
    finally { setResultLoading(false); }
  };
  useEffect(() => {
    let mounted = true;
    (async () => {
      try {
        const guest = JSON.parse(await AsyncStorage.getItem("guest_session") || "null");
        const response = await api.get("/quiz/practice/stream/", { params: { day, ...(guest?.public_session ? { public_session: guest.public_session } : {}) } });
        if (mounted) {
          setState(response.data);
          if (response.data.phase === "completed") loadResult();
        }
      } catch (err: any) {
        if (mounted) setError(err?.response?.data?.error || "Could not load practice questions.");
      } finally { if (mounted) setBusy(false); }
    })();
    return () => { mounted = false; };
  }, []);
  const advance = async (action: "answer" | "next" | "end" | "retake", answer?: string) => {
    if (busy) return;
    setBusy(true);
    try {
      const guest = JSON.parse(await AsyncStorage.getItem("guest_session") || "null");
      const response = await api.post("/quiz/practice/stream/", { day, action, ...(answer ? { answer } : {}), ...(guest?.public_session ? { public_session: guest.public_session } : {}) });
      if (action === "answer") {
        const earnedStars = (count: number) => count >= 30 ? 3 : count >= 22 ? 2 : count >= 15 ? 1 : 0;
        const newStars = earnedStars(response.data.correct_count || 0);
        if (newStars > earnedStars(state?.correct_count || 0)) setStarCelebration(newStars);
      }
      setState(response.data);
      if (response.data.phase === "completed") loadResult();
      if (action === "retake") setResult(null);
      setError("");
    } catch (err: any) { setError(err?.response?.data?.error || "Could not save your answer."); }
    finally { setBusy(false); }
  };
  const question = state?.question;
  const selected = question?.selected_answer;
  const locked = state?.phase === "primary" && !state.can_end && practiceIsLocked(state, now);
  const questionNumber = state?.phase === "retry"
    ? (state.retry_correct_count || 0) + (state.retry_wrong_count || 0) + (selected ? 0 : 1)
    : (state?.correct_count || 0) + (state?.wrong_count || 0) + (selected ? 0 : 1);
  return <View style={{ flex: 1 }}><ScrollView style={{ flex: 1, backgroundColor: colors.page }} contentContainerStyle={{ padding: 20, gap: 18, paddingBottom: 48 }}>
    <TouchableOpacity onPress={() => router.replace({ pathname: "/(tabs)/welcome", params: { module: "practice" } })}><Text style={{ color: colors.link, fontSize: 16 }}>Back to Skillset</Text></TouchableOpacity>
    <Text style={{ color: colors.text, fontSize: 25, fontWeight: "700" }}>{state?.phase === "completed" ? `Level ${day} Result` : `Level ${day} Skillset`}</Text>
    {state && <View style={{ flexDirection: "row", gap: 12 }}><View style={{ flex: 1, padding: 13, backgroundColor: colors.goodBg, borderRadius: 6, borderWidth: 1, borderColor: colors.goodBorder }}><Text style={{ color: colors.good, fontWeight: "800" }}>{state.correct_count} Correct</Text></View><View style={{ flex: 1, padding: 13, backgroundColor: colors.badBg, borderRadius: 6, borderWidth: 1, borderColor: colors.badBorder }}><Text style={{ color: colors.bad, fontWeight: "800" }}>{state.wrong_count} Wrong</Text></View></View>}
    {state && <View style={{ gap: 8 }}><View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}><Text style={{ color: colors.muted, fontSize: 13, fontWeight: "700" }}>Level progress</Text><Text style={{ color: colors.accent, fontWeight: "800" }}>{Math.min(30, state.correct_count + state.wrong_count)}/30</Text></View><View accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 30, now: Math.min(30, state.correct_count + state.wrong_count) }} style={{ height: 10, borderRadius: 5, backgroundColor: colors.border, overflow: "hidden" }}><View style={{ width: `${Math.min(100, (state.correct_count + state.wrong_count) / 30 * 100)}%`, height: "100%", backgroundColor: colors.good }} /></View><Text style={{ color: "#B77917", fontSize: 23, fontWeight: "800" }}>{"★".repeat(state.correct_count >= 30 ? 3 : state.correct_count >= 22 ? 2 : state.correct_count >= 15 ? 1 : 0)}{"☆".repeat(state.correct_count >= 30 ? 0 : state.correct_count >= 22 ? 1 : state.correct_count >= 15 ? 2 : 3)}</Text></View>}
    {busy && !state && <ActivityIndicator color={colors.link} />}
    {!!error && <Text style={{ color: colors.bad }}>{error}</Text>}
    {state?.phase === "completed" && <View style={{ gap: 14 }}>
      <Text style={{ color: colors.accent, fontSize: 25, fontWeight: "800" }}>{"★".repeat(state.stars || 0)}{"☆".repeat(3 - (state.stars || 0))}  {state.stars || 0}/3 Stars</Text>
      <Text style={{ color: colors.good, fontSize: 30, fontWeight: "700" }}>{state.final_percentage}%</Text>
      <Text style={{ color: colors.muted }}>{state.correct_count} of 30 correct</Text>
      {state.locked && state.unlock_at && Date.parse(state.unlock_at) > now && <View style={{ flexDirection: "row", alignItems: "center", gap: 12, padding: 16, borderRadius: 8, borderWidth: 1, borderColor: colors.warning, backgroundColor: colors.warningBg }}><Ionicons name="flash-outline" size={28} color={colors.warning} /><View style={{ flex: 1, gap: 4 }}><Text style={{ color: colors.warning, fontSize: 17, fontWeight: "900" }}>Your energy is low</Text><Text style={{ color: colors.warningText, fontWeight: "800" }}>Recharging in {practiceTimeLeft(state.unlock_at, now)}</Text><SkillsetEnergyGauge unlockAt={state.unlock_at} now={now} /><Text style={{ color: colors.warningText }}>Come back then to play Level {day + 1}!</Text></View></View>}
      {state.can_retake && <TouchableOpacity disabled={busy} onPress={() => advance("retake")} style={{ padding: 15, borderRadius: 8, backgroundColor: "#6533D7", alignItems: "center" }}><Text style={{ color: "#FFFFFF", fontWeight: "700" }}>Retake Level</Text></TouchableOpacity>}
      {resultLoading && !result && <ActivityIndicator color={colors.link} />}
      {result?.results.map((item, index) => <View key={`${item.question_text}-${index}`} style={{ padding: 16, borderRadius: 8, borderLeftWidth: 3, borderLeftColor: item.is_correct ? colors.goodBorder : colors.badBorder, borderTopWidth: 1, borderRightWidth: 1, borderBottomWidth: 1, borderColor: colors.border, backgroundColor: colors.review, gap: 6 }}>
        <Text style={{ color: colors.text, fontWeight: "700" }}>Question {index + 1}: {item.question_text}</Text>
        <Text style={{ color: item.is_correct ? colors.good : colors.bad }}>First answer: {item.selected_answer ? `${item.selected_answer}. ${item[`option_${item.selected_answer.toLowerCase()}` as "option_a" | "option_b" | "option_c" | "option_d"]}` : "Earlier answer not recorded"}</Text>
        <Text style={{ color: colors.good }}>Correct answer: {item.correct_answer}. {item[`option_${item.correct_answer.toLowerCase()}` as "option_a" | "option_b" | "option_c" | "option_d"]}</Text>
        {!!item.explanation && <Text style={{ color: colors.muted }}>Explanation: {item.explanation}</Text>}
      </View>)}
      {result?.next_page && <TouchableOpacity disabled={resultLoading} onPress={() => loadResult(result.next_page!)} style={{ padding: 14, borderRadius: 8, borderWidth: 1, borderColor: colors.border, alignItems: "center" }}><Text style={{ color: colors.text }}>{resultLoading ? "Loading..." : "Load more results"}</Text></TouchableOpacity>}
    </View>}
    {question && <View style={{ gap: 14, padding: 18, borderRadius: 7, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface }}>
      <Text style={{ color: colors.accent, fontSize: 14, fontWeight: "800", textTransform: "uppercase" }}>Level {day}  ·  Question {questionNumber}</Text>
      <Text style={{ color: colors.text, fontSize: 20, fontWeight: "700", lineHeight: 29, marginBottom: 6 }}>{question.question_text}</Text>
      {(["A", "B", "C", "D"] as const).filter(key => question[`option_${key.toLowerCase()}` as keyof QuizQuestion]).map(key => {
        const correct = selected && key === question.correct_answer;
        const wrong = selected === key && key !== question.correct_answer;
        return <TouchableOpacity key={key} disabled={busy || !!selected} onPress={() => advance("answer", key)} style={{ padding: 15, borderRadius: 6, borderWidth: correct || wrong ? 2 : 1, borderColor: correct ? colors.goodBorder : wrong ? colors.badBorder : colors.border, backgroundColor: correct ? colors.goodBg : wrong ? colors.badBg : colors.option, flexDirection: "row", alignItems: "center", gap: 12 }}><View style={{ width: 30, height: 30, borderRadius: 4, borderWidth: 1, borderColor: colors.border, alignItems: "center", justifyContent: "center" }}><Text style={{ color: colors.text, fontWeight: "800" }}>{key}</Text></View><Text style={{ color: colors.text, fontSize: 16, flex: 1 }}>{question[`option_${key.toLowerCase()}` as "option_a" | "option_b" | "option_c" | "option_d"]}</Text>{!!correct && <Ionicons name="checkmark-circle" size={23} color={colors.good} />}{!!wrong && <Ionicons name="close-circle" size={23} color={colors.bad} />}</TouchableOpacity>;
      })}
      {!!selected && <View style={{ padding: 16, borderRadius: 6, borderWidth: 1, borderColor: selected === question.correct_answer ? colors.goodBorder : colors.badBorder, backgroundColor: selected === question.correct_answer ? colors.goodBg : colors.badBg }}><Text style={{ color: selected === question.correct_answer ? colors.good : colors.bad, fontWeight: "800", fontSize: 17 }}>{selected === question.correct_answer ? "Correct answer!" : `Not quite. The answer is ${question.correct_answer}.`}</Text>{!!question.explanation && <Text style={{ color: colors.text, marginTop: 8, lineHeight: 21 }}>{question.explanation}</Text>}</View>}
    </View>}
    {state?.can_end && <TouchableOpacity disabled={busy} onPress={() => advance("end")} style={{ padding: 15, borderRadius: 8, backgroundColor: "#18815A", alignItems: "center" }}><Text style={{ color: "#FFFFFF", fontWeight: "700" }}>End Challenge</Text></TouchableOpacity>}
    {!!selected && !state?.can_end && !state?.can_finish_retry && <TouchableOpacity disabled={busy || !!locked} onPress={() => advance("next")} style={{ padding: 15, borderRadius: 8, backgroundColor: locked ? "#56524D" : "#6533D7", alignItems: "center" }}><Text style={{ color: "#FFFFFF", fontWeight: "700" }}>{locked ? "Practice locked" : "Next question"}</Text></TouchableOpacity>}
    {state?.phase === "primary" && !question && !locked && <TouchableOpacity disabled={busy} onPress={async () => { try { const guest = JSON.parse(await AsyncStorage.getItem("guest_session") || "null"); const response = await api.get("/quiz/practice/stream/", { params: { day, ...(guest?.public_session ? { public_session: guest.public_session } : {}) } }); setState(response.data); } catch { setError("Could not continue practice."); } }} style={{ padding: 15, borderRadius: 8, backgroundColor: "#6533D7", alignItems: "center" }}><Text style={{ color: "#FFFFFF", fontWeight: "700" }}>Continue Practice</Text></TouchableOpacity>}
  </ScrollView>{!!starCelebration && <View pointerEvents="none" style={{ position: "absolute", inset: 0, alignItems: "center", justifyContent: "center" }}>
    {Array.from({ length: 8 }, (_, index) => {
      const angle = index * Math.PI / 4;
      return <Animated.Text key={index} style={{ position: "absolute", color: "#F8C94D", fontSize: 27, opacity: starMotion.interpolate({ inputRange: [0, .08, .78, 1], outputRange: [0, 1, 1, 0] }), transform: [{ translateX: starMotion.interpolate({ inputRange: [0, 1], outputRange: [0, Math.cos(angle) * 145] }) }, { translateY: starMotion.interpolate({ inputRange: [0, 1], outputRange: [0, Math.sin(angle) * 160] }) }, { scale: starMotion.interpolate({ inputRange: [0, .2, 1], outputRange: [.3, 1.2, .8] }) }] }}>★</Animated.Text>;
    })}
    <Animated.View style={{ maxWidth: "88%", flexDirection: "row", alignItems: "center", gap: 10, padding: 20, borderRadius: 8, borderWidth: 1, borderColor: "#F8C94D", backgroundColor: "#17261D", opacity: starMotion.interpolate({ inputRange: [0, .08, .88, 1], outputRange: [0, 1, 1, 0] }), transform: [{ scale: starMotion.interpolate({ inputRange: [0, .12, 1], outputRange: [.65, 1, 1] }) }] }}><Text style={{ fontSize: 34, color: "#F8C94D" }}>★</Text><Text style={{ flexShrink: 1, color: "#FFF8E5", fontWeight: "800", fontSize: 19 }}>Congrats, you earned your {(["", "first", "second", "third"] as const)[starCelebration]} star!</Text></Animated.View>
  </View>}</View>;
}
function AttemptScreen() {
  const { quizId, mode, assignmentId, timed } = useLocalSearchParams<{ quizId?: string; mode?: string; assignmentId?:string; timed?:string }>();
  const routeMode = Array.isArray(mode) ? mode[0] : mode;
  const isPracticeMode = routeMode === "practice";
  const isAssignedTestMode = routeMode === "assigned-test";

  const [quiz, setQuiz] = useState<QuizItem | null>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [result, setResult] = useState<QuizResult | null>(null);
  const [current, setCurrent] = useState(0);
  const [timeLeft, setTimeLeft] = useState(0);
  const quizDeadline = useRef(0);
  const timeoutSent = useRef(false);
  const [resolvedMode, setResolvedMode] = useState<QuizMode | null>(null);
  const [submissionFile, setSubmissionFile] = useState<any>(null);

  const questions = quiz?.questions || [];
  const activeMode: QuizMode = resolvedMode ?? (isAssignedTestMode ? "assigned-test" : isPracticeMode ? "practice" : "excel");
  const isPracticeAttempt = activeMode === "practice";
  const isAssignedTestAttempt = activeMode === "assigned-test";
  const isTechnicalAssignedTest = isAssignedTestAttempt && quiz?.test_type === "technical";
  const isUploadOnlyTest = isAssignedTestAttempt &&
    (quiz?.creation_method === "upload" || !!quiz?.question_paper_url) &&
    questions.length === 0;

  const getPracticeSubmitter = async () => {
    const [guestSessionRaw, studentId, studentName] = await Promise.all([
      AsyncStorage.getItem("guest_session"),
      AsyncStorage.getItem("student_id"),
      AsyncStorage.getItem("student_name"),
    ]);
    const guestSession = guestSessionRaw ? JSON.parse(guestSessionRaw) : {};

    return {
      username: guestSession?.username || studentId || undefined,
      name: guestSession?.name || studentName || undefined,
      email: guestSession?.email,
      mobile: guestSession?.mobile,
      public_session: guestSession?.public_session,
    };
  };

  const returnToSource = () => {
    if (isPracticeAttempt || isPracticeMode) {
      router.replace({ pathname: "/welcome", params: { module: "practice" } } as any);
      return;
    }

      router.replace("/quizzes" as any);
  };

  const loadQuiz = async () => {
    if (!quizId) {
      Alert.alert("Error", "Test id not found.");
      returnToSource();
      return;
    }

    try {
      setLoading(true);
      setResolvedMode(null);
      let selectedQuiz: QuizItem | undefined;

      if (isAssignedTestMode) {
        const response = await api.get(`/tests/${quizId}/questions/`);
        selectedQuiz = {
          id: Number(response.data?.test_id || quizId),
          title: response.data?.test_title || "Upcoming Test",
          description: response.data?.test_description || "",
          test_type: response.data?.test_type,
          creation_method: response.data?.creation_method,
          instructions: response.data?.instructions,
          question_paper_url: response.data?.question_paper_url || null,
          total_questions: response.data?.total_questions || 0,
          total_marks: response.data?.total_questions || 0,
          duration_minutes: response.data?.duration_minutes || 0,
          passing_marks: 50,
          questions: (response.data?.questions || []).map((question: any) => ({
            id: question.id,
            question_text: question.question_text,
            option_a: question.option1,
            option_b: question.option2,
            option_c: question.option3 || "",
            option_d: question.option4 || "",
            correct_answer: question.correct_answer,
            options: [
              { key: "A", text: question.option1 },
              { key: "B", text: question.option2 },
              { key: "C", text: question.option3 || "" },
              { key: "D", text: question.option4 || "" },
            ].filter((option) => option.text),
          })),
        };
        setResolvedMode("assigned-test");
      } else {
        const endpoints = isPracticeMode
          ? [
              { url: "/quiz/practice/", mode: "practice" as const },
              { url: "/quiz/student/", mode: "excel" as const },
            ]
          : [
              { url: "/quiz/student/", mode: "excel" as const },
              { url: "/quiz/practice/", mode: "practice" as const },
            ];

        let lastError: any = null;
        for (const endpoint of endpoints) {
          if (!showPracticeSkillset && endpoint.mode === "practice") continue;
          try {
            const guestSession = endpoint.mode === "practice"
              ? JSON.parse(await AsyncStorage.getItem("guest_session") || "null")
              : null;
            const response = await api.get(endpoint.url, {
              params: guestSession?.public_session ? { public_session: guestSession.public_session } : {},
            });
            const allQuizzes: QuizItem[] = response.data?.results || [];
            selectedQuiz = allQuizzes.find((q) => String(q.id) === String(quizId));
            if (selectedQuiz) {
              setResolvedMode(endpoint.mode);
              break;
            }
          } catch (endpointError) {
            lastError = endpointError;
          }
        }

        if (!selectedQuiz && lastError && isPracticeMode) {
          throw lastError;
        }
      }

      if (!selectedQuiz) {
        Alert.alert("Not Found", `This ${isAssignedTestMode ? "test" : "quiz"} is not available for you.`);
        returnToSource();
        return;
      }

      const seconds = isPracticeMode ? 0 : timed === "1" ? (await api.post(`/assessments/${isAssignedTestMode?'test':'quiz'}/${quizId}/start/`,{assignment_id:assignmentId})).data.seconds : (selectedQuiz.duration_minutes || 0) * 60;
      quizDeadline.current = Date.now() + seconds * 1000;
      timeoutSent.current = false;
      setQuiz(selectedQuiz);
      setTimeLeft(seconds);
      setCurrent(0);
      setAnswers({});
      setResult(null);
      setSubmissionFile(null);
    } catch (error: any) {
      Alert.alert(
        "Error",
        error?.response?.data?.error ||
          `Failed to load ${isAssignedTestMode ? "test" : isPracticeMode ? "skillset" : "quiz"}.`
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadQuiz();
  }, [quizId, isPracticeMode, isAssignedTestMode]);

  useEffect(() => {
    const subscription = BackHandler.addEventListener("hardwareBackPress", () => {
      returnToSource();
      return true;
    });

    return () => subscription.remove();
  }, [isPracticeAttempt, isPracticeMode]);

  useEffect(() => {
    if (!quiz || result || submitting || questions.length === 0 || isPracticeAttempt) return;
    if ((quiz.duration_minutes || 0) > 0 && timeLeft <= 0) {
      // Technical tests require an uploaded answer file, so they cannot be
      // auto-submitted as an empty multiple-choice answer payload.
      if (isAssignedTestAttempt || isTechnicalAssignedTest || timeoutSent.current) return;
      timeoutSent.current = true;
      submitQuiz(true);
      return;
    }
    const timer = setInterval(() => setTimeLeft((seconds) => isAssignedTestAttempt || isPracticeAttempt
      ? Math.max(seconds - 1, 0)
      : Math.max(0, Math.ceil((quizDeadline.current - Date.now()) / 1000))), 1000);
    return () => clearInterval(timer);
  }, [quiz, result, submitting, timeLeft, questions.length, isTechnicalAssignedTest]);

  const heading = useMemo(() => {
    return quiz?.title || "Aptitude Test";
  }, [quiz]);

  const selectAnswer = (questionId: number, option: string) => {
    if (result) return;
    if (!isAssignedTestAttempt && !isPracticeAttempt && Date.now() >= quizDeadline.current) return;
    if (answers[questionId]) return;
    setAnswers((prev) => ({ ...prev, [questionId]: option }));
  };

  const handleSubmit = async () => {
    if (!quiz) return;

    if (isTechnicalAssignedTest || isUploadOnlyTest) {
      submitUploadedTest();
      return;
    }

    const answeredCount = Object.keys(answers).length;
    if (answeredCount < questions.length) {
      Alert.alert(
        isAssignedTestAttempt || isPracticeAttempt ? "Submit Test" : "Submit Quiz",
        `You answered ${answeredCount}/${questions.length} questions. Submit anyway?`,
        [
          { text: "Cancel", style: "cancel" },
          { text: "Submit", onPress: () => submitQuiz(false) },
        ]
      );
      return;
    }

    submitQuiz(false);
  };

  const submitQuiz = async (autoSubmitted = false) => {
    if (!quiz) return;

    try {
      setSubmitting(true);
      const payloadAnswers: Record<string, string> = {};
      Object.entries(answers).forEach(([questionId, option]) => {
        payloadAnswers[String(questionId)] = option;
      });

      const submitUrl = isAssignedTestAttempt
        ? `/tests/${quiz.id}/take/`
        : isPracticeAttempt
        ? `/quiz/practice/${quiz.id}/submit/`
        : `/quiz/${quiz.id}/take/`;
      const practiceSubmitter = isPracticeAttempt ? await getPracticeSubmitter() : {};
      const response = await api.post(submitUrl, {
        answers: payloadAnswers,
        assignment_id:assignmentId,
        auto_submitted: autoSubmitted,
        ...(isPracticeAttempt && quiz.practice_token ? { practice_token: quiz.practice_token } : {}),
        ...practiceSubmitter,
      });

      const resultData = {
        ...response.data,
        total_marks: response.data?.total_marks ?? response.data?.total_questions ?? 0,
        correct_count: response.data?.correct_count ?? response.data?.score ?? 0,
      };

      setResult(resultData);

      if (isPracticeAttempt) {
        const correctAnswers = response.data?.correct_answers || {};
        setQuiz((currentQuiz) => currentQuiz ? {
          ...currentQuiz,
          questions: currentQuiz.questions?.map((question) => ({
            ...question,
            correct_answer: correctAnswers[String(question.id)] || question.correct_answer,
          })) || [],
        } : currentQuiz);
        await savePublicPracticeResult(quiz, resultData);
      }
    } catch (error: any) {
      Alert.alert(
        "Error",
        error?.response?.data?.error ||
          `Failed to submit ${isAssignedTestAttempt ? "test" : isPracticeAttempt ? "skillset" : "quiz"}.`
      );
    } finally {
      setSubmitting(false);
    }
  };

  const pickSubmissionFile = async () => {
    try {
      const picked = await DocumentPicker.getDocumentAsync({
        copyToCacheDirectory: true,
        multiple: false,
      });
      if (picked.canceled) return;
      setSubmissionFile(picked.assets?.[0] || null);
    } catch (error) {
      Alert.alert("File selection failed", "Unable to select this file. Please try again.");
    }
  };

  const submitUploadedTest = async () => {
    if (!quiz) return;
    if (!submissionFile) {
      Alert.alert("Upload required", "Please choose your answer file before submitting the test.");
      return;
    }

    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 120000);
    try {
      setSubmitting(true);
      const formData = new FormData();
      if (assignmentId) formData.append("assignment_id",assignmentId);
      formData.append("submission_file", {
        uri: submissionFile.uri,
        name: submissionFile.name || "answer-file",
        type: submissionFile.mimeType || "application/octet-stream",
      } as any);

      const token = await AsyncStorage.getItem("access_token");
      const response = await fetch(api.getUri({ url: `/tests/${quiz.id}/take/` }), {
        method: "POST",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: formData,
        signal: controller.signal,
      });
      const responseData = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(responseData.error || responseData.detail || `Upload failed (${response.status}).`);

      setResult({
        ...responseData,
        total_marks: responseData?.total_marks ?? responseData?.total_questions ?? 0,
        correct_count: 0,
      });
    } catch (error: any) {
      Alert.alert("Error", error?.name === "AbortError" ? "Upload timed out. Please try again." : error?.message || "Failed to submit test.");
    } finally {
      clearTimeout(timeout);
      setSubmitting(false);
    }
  };

  const handleRestart = () => {
    loadQuiz();
  };

  const savePublicPracticeResult = async (quizItem: QuizItem, resultData: QuizResult) => {
    try {
      const practiceSubmitter = await getPracticeSubmitter();
      const username = practiceSubmitter.username || practiceSubmitter.name || "public";
      const storedRaw = await AsyncStorage.getItem(PUBLIC_PRACTICE_RESULTS_KEY);
      const stored = storedRaw ? JSON.parse(storedRaw) : [];
      const list = Array.isArray(stored) ? stored : [];

      list.push({
        username,
        quiz_id: quizItem.id,
        quiz_title: quizItem.title,
        score: resultData.score,
        total_marks: resultData.total_marks,
        percentage: resultData.percentage,
        is_passed: resultData.is_passed,
        correct_count: resultData.correct_count,
        wrong_count: resultData.wrong_count,
        attempted_count: resultData.attempted_count,
        total_questions: resultData.total_questions,
        completed_at: new Date().toISOString(),
      });

      await AsyncStorage.setItem(PUBLIC_PRACTICE_RESULTS_KEY, JSON.stringify(list));
    } catch (error) {
      console.log("PUBLIC PRACTICE RESULT SAVE ERROR:", error);
    }
  };

  const formatTime = (seconds: number) => {
    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return `${mins}:${secs.toString().padStart(2, "0")}`;
  };

  const getQuestionOptions = (question: QuizQuestion) => (
    question.options?.length ? question.options : [
      { key: "A", text: question.option_a },
      { key: "B", text: question.option_b },
      { key: "C", text: question.option_c || "" },
      { key: "D", text: question.option_d || "" },
    ].filter((item) => item.text)
  );

  if (loading) {
    return (
      <View style={styles.loaderWrap}>
        <ActivityIndicator size="large" color="#5523D2" />
        <Text style={styles.loaderText}>Loading test...</Text>
      </View>
    );
  }

  if (!quiz) {
    return (
      <View style={styles.loaderWrap}>
        <Text style={styles.loaderText}>
          {isAssignedTestAttempt ? "Test" : isPracticeAttempt ? "Skillset" : "Quiz"} not found.
        </Text>
      </View>
    );
  }

  return (
    <ScrollView contentContainerStyle={styles.container}>
      <Text style={styles.heading}>{heading}</Text>

      {quiz.description ? (
        <Text style={styles.description}>{quiz.description}</Text>
      ) : null}

      <View style={styles.summaryRow}>
        <Text style={styles.summaryText}>
          {isAssignedTestAttempt ? "Test" : isPracticeAttempt ? "Questions" : "Quiz"}: {isPracticeAttempt ? questions.length : current + 1}/{questions.length || 0}
        </Text>
        {!isPracticeAttempt && (quiz.duration_minutes || 0) > 0 ? (
          <Text style={[styles.summaryText, timeLeft <= 60 && styles.timerDanger]}>
            Time: {formatTime(timeLeft)}
          </Text>
        ) : !isPracticeAttempt ? (
          <Text style={styles.summaryText}>No Timer</Text>
        ) : null}
      </View>

      <View style={styles.progressTrack}>
        <View
          style={[
            styles.progressBar,
            {
              width: `${questions.length ? ((isPracticeAttempt ? Object.keys(answers).length : current + 1) / questions.length) * 100 : 0}%`,
            },
          ]}
        />
      </View>

      {isUploadOnlyTest ? (
        <View style={styles.card}>
          <Text style={styles.question}>Question Paper Test</Text>
          {!!quiz.instructions && <Text style={styles.description}>{quiz.instructions}</Text>}
          {!!quiz.question_paper_url && (
            <TouchableOpacity
              style={styles.paperBtn}
              onPress={() => Linking.openURL(quiz.question_paper_url || "").catch(() => Alert.alert("Unable to open", "Could not open the question paper."))}
            >
              <Text style={styles.paperBtnText}>View Test PDF</Text>
            </TouchableOpacity>
          )}
          <TouchableOpacity style={styles.uploadBtn} onPress={pickSubmissionFile}>
            <Text style={styles.uploadBtnText}>
              {submissionFile?.name ? `Selected: ${submissionFile.name}` : "Choose Answer File"}
            </Text>
          </TouchableOpacity>
          <Text style={styles.uploadHint}>For folder submissions, compress the folder as ZIP and upload it here.</Text>
        </View>
      ) : questions.length === 0 ? (
        <View style={styles.card}>
          <Text style={styles.question}>No questions available for this quiz.</Text>
        </View>
      ) : (isPracticeAttempt ? questions : [questions[current]]).map((q, practiceIndex) => {
          const userAnswer = answers[q.id];
          const correctAnswer = String(q.correct_answer || "").toUpperCase();
          const hasAnswerFeedback = !!userAnswer && !!correctAnswer;
          const options = getQuestionOptions(q);

          return (
            <View key={q.id} style={styles.card}>
              <View style={styles.questionTopRow}>
                <Text style={styles.questionCount}>
                  Question {isPracticeAttempt ? practiceIndex + 1 : current + 1} of {questions.length}
                </Text>
                {userAnswer ? (
                  <Text
                    style={[
                      styles.answerPill,
                      hasAnswerFeedback && userAnswer === correctAnswer
                        ? styles.answerPillCorrect
                        : hasAnswerFeedback
                          ? styles.answerPillWrong
                          : null,
                    ]}
                  >
                    {hasAnswerFeedback
                      ? userAnswer === correctAnswer
                        ? "Correct"
                        : "Wrong"
                      : "Answered"}
                  </Text>
                ) : (
                  <Text style={styles.pendingPill}>Pending</Text>
                )}
              </View>
              <Text style={styles.question}>
                {q.question_text}
              </Text>

              {options.map((opt) => (
                <TouchableOpacity
                  key={opt.key}
                  style={[
                    styles.optionBtn,
                    userAnswer === opt.key && styles.selectedOptionBtn,
                    hasAnswerFeedback &&
                      opt.key === correctAnswer &&
                      styles.correctOptionBtn,
                    hasAnswerFeedback &&
                      userAnswer === opt.key &&
                      opt.key !== correctAnswer &&
                      styles.wrongOptionBtn,
                  ]}
                  onPress={() => selectAnswer(q.id, opt.key)}
                  disabled={!!result}
                >
                  <Text
                    style={[
                      styles.optionText,
                      userAnswer === opt.key && styles.selectedOptionText,
                      hasAnswerFeedback &&
                        (opt.key === correctAnswer || userAnswer === opt.key) &&
                        styles.feedbackOptionText,
                    ]}
                  >
                    {opt.key}. {opt.text}
                  </Text>
                </TouchableOpacity>
              ))}

              {hasAnswerFeedback ? (
                <View
                  style={[
                    styles.feedbackBox,
                    userAnswer === correctAnswer
                      ? styles.feedbackBoxCorrect
                      : styles.feedbackBoxWrong,
                  ]}
                >
                  <Text style={styles.feedbackTitle}>
                    {userAnswer === correctAnswer ? "Great! Correct answer." : "Right answer shown above."}
                  </Text>
                  <Text style={styles.feedbackText}>
                    Correct Answer: {correctAnswer}
                  </Text>
                  {isPracticeAttempt && !!q.explanation && <Text style={styles.feedbackText}>{q.explanation}</Text>}
                </View>
              ) : null}
            </View>
          );
        })}

      {isTechnicalAssignedTest && questions.length > 0 && !result ? (
        <View style={styles.card}>
          <Text style={styles.question}>Submit your technical test answer</Text>
          {!!quiz.question_paper_url && (
            <TouchableOpacity
              style={styles.paperBtn}
              onPress={() => Linking.openURL(quiz.question_paper_url || "").catch(() => Alert.alert("Unable to open", "Could not open the question paper."))}
            >
              <Text style={styles.paperBtnText}>View Test File</Text>
            </TouchableOpacity>
          )}
          <TouchableOpacity style={styles.uploadBtn} onPress={pickSubmissionFile}>
            <Text style={styles.uploadBtnText}>
              {submissionFile?.name ? `Selected: ${submissionFile.name}` : "Choose Answer File"}
            </Text>
          </TouchableOpacity>
          <Text style={styles.uploadHint}>For folder submissions, compress the folder as ZIP and upload it here.</Text>
        </View>
      ) : null}

      {!isPracticeAttempt && !result && questions.length > 0 ? (
        <View style={styles.navRow}>
          <TouchableOpacity
            style={[styles.navBtn, current === 0 && styles.disabledBtn]}
            onPress={() => setCurrent((idx) => Math.max(idx - 1, 0))}
            disabled={current === 0}
          >
            <Text style={styles.navText}>Previous</Text>
          </TouchableOpacity>
          {current < questions.length - 1 ? (
            <TouchableOpacity
              style={styles.navBtn}
              onPress={() => setCurrent((idx) => Math.min(idx + 1, questions.length - 1))}
            >
              <Text style={styles.navText}>Next</Text>
            </TouchableOpacity>
          ) : null}
        </View>
      ) : null}

      {!result ? (
        <TouchableOpacity
          style={[styles.submitBtn, submitting && { opacity: 0.7 }]}
          onPress={handleSubmit}
          disabled={submitting || (questions.length === 0 && !isUploadOnlyTest && !isTechnicalAssignedTest)}
        >
          <Text style={styles.submitText}>
            {submitting ? "Submitting..." : isAssignedTestAttempt || isPracticeAttempt ? "Submit Test" : "Submit Quiz"}
          </Text>
        </TouchableOpacity>
      ) : (
        <>
          {isTechnicalAssignedTest || isUploadOnlyTest ? (
            <>
              <Text style={styles.scoreText}>Test Submitted</Text>
              <Text style={styles.resultText}>Your answer file was submitted. Your mentor will update the mark after review.</Text>
            </>
          ) : (
            <>
              <Text style={styles.scoreText}>
                Your Score: {result.score} / {result.total_marks}
              </Text>
              <Text style={styles.resultText}>
                Percentage: {result.percentage}% | {result.is_passed ? "Passed" : "Failed"}
              </Text>
            </>
          )}

          {questions.length > 0 && <View style={styles.reviewSection}>
            <Text style={styles.reviewTitle}>Answer Review</Text>
            <Text style={styles.reviewSubtitle}>
              Check every question with your answer and the correct answer.
            </Text>

            {questions.map((question, index) => {
              const selectedKey = answers[question.id] || "";
              const correctKey = String(question.correct_answer || "").toUpperCase();
              const options = getQuestionOptions(question);
              const selectedOption = options.find((option) => option.key === selectedKey);
              const correctOption = options.find((option) => option.key === correctKey);
              const isCorrect = !!selectedKey && !!correctKey && selectedKey === correctKey;
              const statusStyle = !selectedKey
                ? styles.reviewStatusMissed
                : isCorrect
                  ? styles.reviewStatusCorrect
                  : styles.reviewStatusWrong;
              const statusText = !selectedKey ? "Not Answered" : isCorrect ? "Correct" : "Wrong";

              return (
                <View key={question.id} style={styles.reviewCard}>
                  <View style={styles.reviewTopRow}>
                    <Text style={styles.reviewCount}>Question {index + 1}</Text>
                    <Text style={[styles.reviewStatus, statusStyle]}>{statusText}</Text>
                  </View>
                  <Text style={styles.reviewQuestion}>{question.question_text}</Text>

                  <View style={styles.reviewAnswerBox}>
                    <Text style={styles.reviewLabel}>Your Answer</Text>
                    <Text style={[styles.reviewAnswerText, !selectedKey ? styles.reviewMutedText : isCorrect ? styles.reviewGreenText : styles.reviewRedText]}>
                      {selectedKey && selectedOption
                        ? `${selectedKey}. ${selectedOption.text}`
                        : "Not answered"}
                    </Text>
                  </View>

                  <View style={[styles.reviewAnswerBox, styles.reviewCorrectBox]}>
                    <Text style={styles.reviewLabel}>Correct Answer</Text>
                    <Text style={[styles.reviewAnswerText, styles.reviewGreenText]}>
                      {correctKey && correctOption
                        ? `${correctKey}. ${correctOption.text}`
                        : correctKey || "Correct answer not available"}
                    </Text>
                  </View>
                  {!!result.explanations?.[String(question.id)] && (
                    <View style={styles.reviewAnswerBox}>
                      <Text style={styles.reviewLabel}>Explanation</Text>
                      <Text style={styles.reviewAnswerText}>{result.explanations[String(question.id)]}</Text>
                    </View>
                  )}
                </View>
              );
            })}
          </View>}

          {isPracticeAttempt ? (
            <TouchableOpacity style={styles.restartBtn} onPress={handleRestart}>
              <Text style={styles.restartText}>Retry Test</Text>
            </TouchableOpacity>
          ) : (
            <TouchableOpacity style={styles.backBtn} onPress={returnToSource}>
              <Text style={styles.backText}>Back to Tests</Text>
            </TouchableOpacity>
          )}
        </>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: {
    padding: 20,
    backgroundColor: "#F6F3FF",
    flexGrow: 1,
  },
  loaderWrap: {
    flex: 1,
    justifyContent: "center",
    alignItems: "center",
    backgroundColor: "white",
    padding: 20,
  },
  loaderText: { marginTop: 12, fontSize: 14, color: "#444" },
  heading: {
    fontSize: 27,
    lineHeight: 34,
    fontWeight: "900",
    marginBottom: 12,
    textAlign: "center",
    color: "#5523D2",
    letterSpacing: 0,
  },
  description: {
    fontSize: 14,
    color: "#555",
    textAlign: "center",
    marginBottom: 20,
  },
  summaryRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    backgroundColor: "#FFFFFF",
    borderRadius: 18,
    padding: 14,
    marginBottom: 10,
    borderWidth: 1,
    borderColor: "#E9D5FF",
    shadowColor: "#5523D2",
    shadowOpacity: 0.08,
    shadowRadius: 10,
    shadowOffset: { width: 0, height: 5 },
    elevation: 2,
  },
  summaryText: { color: "#4C1D95", fontWeight: "800" },
  timerDanger: { color: "#DC2626" },
  progressTrack: {
    height: 9,
    borderRadius: 10,
    backgroundColor: "#E5E7EB",
    overflow: "hidden",
    marginBottom: 16,
  },
  progressBar: {
    height: "100%",
    borderRadius: 10,
    backgroundColor: "#16A34A",
  },
  card: {
    backgroundColor: "#FFFFFF",
    padding: 18,
    borderRadius: 22,
    marginBottom: 16,
    borderWidth: 1,
    borderColor: "#E9D5FF",
    shadowColor: "#5523D2",
    shadowOpacity: 0.10,
    shadowRadius: 16,
    shadowOffset: { width: 0, height: 8 },
    elevation: 4,
  },
  questionTopRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    marginBottom: 12,
    gap: 10,
  },
  questionCount: {
    color: "#7C3AED",
    fontSize: 12,
    fontWeight: "900",
    textTransform: "uppercase",
  },
  pendingPill: {
    color: "#475467",
    backgroundColor: "#F2F4F7",
    borderRadius: 14,
    paddingHorizontal: 10,
    paddingVertical: 5,
    fontSize: 11,
    fontWeight: "900",
    overflow: "hidden",
  },
  answerPill: {
    color: "#475467",
    backgroundColor: "#F2F4F7",
    borderRadius: 14,
    paddingHorizontal: 10,
    paddingVertical: 5,
    fontSize: 11,
    fontWeight: "900",
    overflow: "hidden",
  },
  answerPillCorrect: {
    color: "#FFFFFF",
    backgroundColor: "#16A34A",
  },
  answerPillWrong: {
    color: "#FFFFFF",
    backgroundColor: "#DC2626",
  },
  question: {
    color: "#101828",
    fontSize: 18,
    lineHeight: 26,
    fontWeight: "bold",
    marginBottom: 16,
  },
  optionBtn: {
    padding: 14,
    backgroundColor: "#FBF9FF",
    borderRadius: 16,
    marginBottom: 10,
    borderWidth: 1,
    borderColor: "#E9D5FF",
  },
  selectedOptionBtn: {
    backgroundColor: "#6D28D9",
    borderColor: "#6D28D9",
  },
  correctOptionBtn: {
    backgroundColor: "#16A34A",
    borderColor: "#15803D",
  },
  wrongOptionBtn: {
    backgroundColor: "#DC2626",
    borderColor: "#B91C1C",
  },
  optionText: { fontSize: 15, fontWeight: "600" },
  selectedOptionText: { color: "white" },
  feedbackOptionText: { color: "#FFFFFF" },
  feedbackBox: {
    borderRadius: 14,
    padding: 13,
    marginTop: 6,
    borderWidth: 1,
  },
  feedbackBoxCorrect: {
    backgroundColor: "#ECFDF3",
    borderColor: "#22C55E",
  },
  feedbackBoxWrong: {
    backgroundColor: "#FEF2F2",
    borderColor: "#FCA5A5",
  },
  feedbackTitle: {
    color: "#101828",
    fontSize: 14,
    fontWeight: "900",
  },
  feedbackText: {
    color: "#475467",
    fontSize: 13,
    fontWeight: "700",
    marginTop: 3,
  },
  paperBtn: {
    backgroundColor: "#5523D2",
    borderRadius: 16,
    paddingVertical: 14,
    alignItems: "center",
    marginTop: 16,
  },
  paperBtnText: {
    color: "#FFFFFF",
    fontSize: 16,
    fontWeight: "900",
  },
  uploadBtn: {
    backgroundColor: "#F8F5FF",
    borderWidth: 1,
    borderColor: "#C4B5FD",
    borderRadius: 16,
    paddingVertical: 14,
    paddingHorizontal: 14,
    alignItems: "center",
    marginTop: 12,
  },
  uploadBtnText: {
    color: "#4C1D95",
    fontSize: 15,
    fontWeight: "900",
    textAlign: "center",
  },
  uploadHint: {
    color: "#667085",
    fontSize: 12,
    fontWeight: "700",
    textAlign: "center",
    marginTop: 10,
  },
  navRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    gap: 12,
    marginBottom: 14,
  },
  navBtn: {
    flex: 1,
    backgroundColor: "#111827",
    borderRadius: 16,
    paddingVertical: 13,
    alignItems: "center",
  },
  disabledBtn: { opacity: 0.45 },
  navText: { color: "#FFFFFF", fontWeight: "800" },
  submitBtn: {
    backgroundColor: "#6D28D9",
    paddingVertical: 14,
    borderRadius: 18,
    alignItems: "center",
    marginTop: 20,
  },
  submitText: { color: "white", fontSize: 18, fontWeight: "bold" },
  scoreText: {
    fontSize: 20,
    fontWeight: "bold",
    marginTop: 20,
    textAlign: "center",
  },
  resultText: {
    fontSize: 16,
    marginTop: 8,
    textAlign: "center",
    color: "#333",
  },
  reviewSection: {
    marginTop: 22,
    marginBottom: 8,
  },
  reviewTitle: {
    color: "#111827",
    fontSize: 22,
    fontWeight: "900",
    textAlign: "center",
  },
  reviewSubtitle: {
    color: "#667085",
    fontSize: 13,
    fontWeight: "700",
    textAlign: "center",
    marginTop: 6,
    marginBottom: 14,
  },
  reviewCard: {
    backgroundColor: "#FFFFFF",
    borderRadius: 18,
    padding: 16,
    marginBottom: 14,
    borderWidth: 1,
    borderColor: "#E9D5FF",
    shadowColor: "#111827",
    shadowOpacity: 0.07,
    shadowRadius: 14,
    shadowOffset: { width: 0, height: 7 },
    elevation: 3,
  },
  reviewTopRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    gap: 10,
    marginBottom: 10,
  },
  reviewCount: {
    color: "#6D28D9",
    fontSize: 12,
    fontWeight: "900",
    textTransform: "uppercase",
  },
  reviewStatus: {
    borderRadius: 14,
    paddingHorizontal: 10,
    paddingVertical: 5,
    color: "#FFFFFF",
    fontSize: 11,
    fontWeight: "900",
    overflow: "hidden",
  },
  reviewStatusCorrect: {
    backgroundColor: "#16A34A",
  },
  reviewStatusWrong: {
    backgroundColor: "#DC2626",
  },
  reviewStatusMissed: {
    backgroundColor: "#667085",
  },
  reviewQuestion: {
    color: "#111827",
    fontSize: 16,
    lineHeight: 23,
    fontWeight: "900",
    marginBottom: 12,
  },
  reviewAnswerBox: {
    backgroundColor: "#F8FAFC",
    borderRadius: 14,
    padding: 12,
    marginTop: 9,
    borderWidth: 1,
    borderColor: "#E5E7EB",
  },
  reviewCorrectBox: {
    backgroundColor: "#ECFDF3",
    borderColor: "#BBF7D0",
  },
  reviewLabel: {
    color: "#667085",
    fontSize: 11,
    fontWeight: "900",
    textTransform: "uppercase",
    marginBottom: 5,
  },
  reviewAnswerText: {
    color: "#111827",
    fontSize: 14,
    lineHeight: 20,
    fontWeight: "800",
  },
  reviewGreenText: {
    color: "#15803D",
  },
  reviewRedText: {
    color: "#B91C1C",
  },
  reviewMutedText: {
    color: "#667085",
  },
  restartBtn: {
    marginTop: 15,
    backgroundColor: "#5523D2",
    paddingVertical: 12,
    borderRadius: 30,
    alignItems: "center",
    width: "60%",
    alignSelf: "center",
  },
  restartText: { color: "white", fontSize: 16, fontWeight: "bold" },
  backBtn: {
    marginTop: 15,
    backgroundColor: "#5523D2",
    paddingVertical: 12,
    borderRadius: 30,
    alignItems: "center",
    width: "60%",
    alignSelf: "center",
  },
  backText: { color: "white", fontSize: 16, fontWeight: "bold" },
});
