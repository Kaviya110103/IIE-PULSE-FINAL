import api, { getAuthHeaders } from "@/services/api";
import { Ionicons } from "@expo/vector-icons";
import AsyncStorage from "@react-native-async-storage/async-storage";
import * as FileSystem from "expo-file-system/legacy";
import * as IntentLauncher from "expo-intent-launcher";
import { useLocalSearchParams, useRouter } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, Alert, Image, Linking, Modal, Platform, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from "react-native";

type Report = {
  id: number | string;
  is_completed: boolean;
  student?: Record<string, any>;
  course_batch?: Record<string, any>;
  sessions?: Record<string, any>[];
  attendance?: Record<string, any>;
  materials?: Record<string, any>[];
  quizzes?: Record<string, any>[];
  tests?: Record<string, any>[];
  fees?: Record<string, any>;
  trainer_content_summary?: Record<string, any>[];
};
type Certificate = { id: number; course_name: string; batch_id?: string; student_id?: string; generated_at?: string };
type PreviewPage = { image: string; width: number; height: number };

const money = (value: unknown) => `₹${Number(value || 0).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
const value = (item: unknown) => item === null || item === undefined || item === "" ? "—" : String(item);

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return <View style={styles.section}><Text style={styles.sectionTitle}>{title}</Text>{children}</View>;
}

function Detail({ label, content }: { label: string; content: unknown }) {
  return <View style={styles.detail}><Text style={styles.detailLabel}>{label}</Text><Text style={styles.detailValue}>{value(content)}</Text></View>;
}

export default function CourseDocumentsScreen() {
  const router = useRouter();
  const { mode } = useLocalSearchParams<{ mode?: string }>();
  const certificatesMode = mode === "certificates";
  const [reports, setReports] = useState<Report[]>([]);
  const [certificates, setCertificates] = useState<Certificate[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<{ title: string; pages: PreviewPage[] } | null>(null);

  const load = useCallback(async () => {
    try {
      const token = await AsyncStorage.getItem("access_token");
      if (!token) {
        setError("Reports and certificates are available only to enrolled students.");
        setReports([]);
        setCertificates([]);
        return;
      }
      const response = await api.get(certificatesMode ? "/student/certificates/" : "/student/completion-report/");
      const rows = response.data?.results || [];
      if (certificatesMode) setCertificates(rows);
      else {
        setReports(rows);
        setSelectedId(current => rows.some((row: Report) => String(row.id) === current) ? current : String(rows[0]?.id || ""));
      }
      setError("");
    } catch (err: any) {
      setError(err?.response?.status === 403 ? "Only enrolled students can access this page." : err?.response?.data?.error || "Unable to load this page. Please try again.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [certificatesMode]);

  useEffect(() => { load(); }, [load]);

  const openPreview = async (endpoint: string, title: string) => {
    try {
      setBusy(true);
      const response = await api.get(endpoint, { timeout: 60000 });
      if (!response.data?.pages?.length) throw new Error("The PDF is empty.");
      setPreview({ title, pages: response.data.pages });
    } catch (err: any) {
      Alert.alert("Unable to open PDF", err?.response?.data?.error || err?.message || "Please try again.");
    } finally { setBusy(false); }
  };

  const openPdf = async (endpoint: string, fileName: string) => {
    try {
      setBusy(true);
      const base = String(api.defaults.baseURL || "").replace(/\/$/, "");
      const fileUri = `${FileSystem.cacheDirectory}${fileName}`;
      const headers = await getAuthHeaders();
      const download = await FileSystem.downloadAsync(`${base}/${endpoint.replace(/^\//, "")}`, fileUri, { headers: headers.Authorization ? { Authorization: headers.Authorization } : {} });
      if (download.status !== 200) throw new Error("The PDF could not be downloaded.");
      if (Platform.OS === "android") {
        const contentUri = await FileSystem.getContentUriAsync(fileUri);
        await IntentLauncher.startActivityAsync("android.intent.action.VIEW", { data: contentUri, flags: 1, type: "application/pdf" });
      } else {
        await Linking.openURL(fileUri);
      }
    } catch (err: any) {
      Alert.alert("Unable to open PDF", err?.message || "Please try again.");
    } finally { setBusy(false); }
  };

  const report = reports.find(item => String(item.id) === selectedId) || reports[0];
  const batch = report?.course_batch || {};
  const student = report?.student || {};
  const attendance = report?.attendance || {};
  const fees = report?.fees || {};

  return <View style={styles.screen}>
    <View style={styles.header}>
      <Pressable onPress={() => router.replace("/welcome" as any)} style={styles.back}><Ionicons name="arrow-back" size={22} color="#FFFFFF" /></Pressable>
      <View><Text style={styles.kicker}>MY LEARNING</Text><Text style={styles.heading}>{certificatesMode ? "Certificates" : "Course Reports"}</Text></View>
    </View>
    {loading ? <ActivityIndicator style={styles.loading} color="#227B67" size="large" /> :
      <ScrollView refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); load(); }} />} contentContainerStyle={styles.content}>
        {error ? <Text style={styles.error}>{error}</Text> : certificatesMode ? (
          certificates.length ? certificates.map(item => <View key={item.id} style={styles.certificateCard}>
            <View style={styles.cardTop}><Ionicons name="ribbon" size={26} color="#C88736" /><Text style={styles.courseName}>{item.course_name}</Text></View>
            <Detail label="Batch" content={item.batch_id} /><Detail label="Student ID" content={item.student_id} />
            <Detail label="Issued" content={item.generated_at ? new Date(item.generated_at).toLocaleDateString("en-IN") : "—"} />
            <View style={styles.actions}>
              <Pressable disabled={busy} style={styles.action} onPress={() => openPreview(`/completed-students/${item.id}/certificate/?preview=1`, item.course_name)}><Ionicons name="eye-outline" size={17} color="#FFFFFF" /><Text style={styles.actionText}>View</Text></Pressable>
              <Pressable disabled={busy} style={styles.secondaryAction} onPress={() => openPdf(`completed-students/${item.id}/certificate/`, `IIE_Certificate_${item.id}.pdf`)}><Ionicons name="download-outline" size={17} color="#227B67" /><Text style={styles.secondaryText}>PDF</Text></Pressable>
            </View>
          </View>) : <Text style={styles.empty}>Certificates will appear here after an administrator issues them.</Text>
        ) : reports.length ? <>
          {reports.length > 1 && <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.tabs}>{reports.map(item => <Pressable key={item.id} onPress={() => setSelectedId(String(item.id))} style={[styles.tab, String(item.id) === String(report?.id) && styles.activeTab]}><Text style={[styles.tabText, String(item.id) === String(report?.id) && styles.activeTabText]}>{item.course_batch?.course_name || "Course"}</Text></Pressable>)}</ScrollView>}
          <View style={styles.reportIntro}><Text style={styles.courseName}>{batch.course_name || "Course"}</Text><Text style={styles.subtle}>{batch.batch_id || "Batch"}</Text><Text style={styles.status}>{report?.is_completed ? "Completed" : "In progress"}</Text></View>
          {report?.is_completed && <View style={styles.actions}>
            <Pressable disabled={busy} style={styles.action} onPress={() => openPreview(`student/completion-report/download/?report_id=${report.id}&preview=1`, "Course Completion Report")}><Ionicons name="eye-outline" size={17} color="#FFFFFF" /><Text style={styles.actionText}>View report</Text></Pressable>
            <Pressable disabled={busy} style={styles.secondaryAction} onPress={() => openPdf(`student/completion-report/download/?report_id=${report.id}`, `IIE_Report_${report.id}.pdf`)}><Ionicons name="download-outline" size={17} color="#227B67" /><Text style={styles.secondaryText}>PDF</Text></Pressable>
          </View>}
          <Section title="Student"><Detail label="Name" content={student.name} /><Detail label="Student ID" content={student.student_id} /><Detail label="Email" content={student.email} /><Detail label="Mobile" content={student.mobile_no} /><Detail label="Date of birth" content={student.date_of_birth} /><Detail label="Gender" content={student.gender} /><Detail label="Qualification" content={student.qualification} /><Detail label="Branch" content={student.branch} /><Detail label="City" content={student.city} /></Section>
          <Section title="Course and batch"><Detail label="Trainer" content={batch.trainer_name} /><Detail label="Start" content={batch.batch_start_date} /><Detail label="End" content={batch.batch_end_date} /><Detail label="Completion date" content={batch.completion_date || "In progress"} /><Detail label="Sessions" content={`${batch.total_sessions_completed || 0} / ${batch.total_sessions || 0}`} /></Section>
          <Section title="Sessions">{report?.sessions?.length ? report.sessions.map((item, index) => <View key={index} style={styles.listRow}><Text style={styles.rowTitle}>{item.session_number}. {item.title}</Text><Text style={styles.subtle}>Trainer: {item.trainer_completed ? "Completed" : "Not marked"}  ·  Student: {item.student_completed ? "Completed" : "Pending"}</Text></View>) : <Text style={styles.subtle}>No session records yet.</Text>}</Section>
          <Section title="Attendance"><Detail label="Days marked" content={attendance.total_attendance || 0} /><Detail label="Present" content={attendance.present_count || 0} /><Detail label="Percentage" content={`${attendance.attendance_percentage || 0}%`} />{attendance.records?.map((item: any, index: number) => <Detail key={index} label={item.date} content={item.status} />)}</Section>
          <Section title="Learning materials">{report?.materials?.length ? report.materials.map((item, index) => <View key={index} style={styles.listRow}><Text style={styles.rowTitle}>{item.title}</Text><Text style={styles.subtle}>{item.uploaded_by || "Trainer"} · {item.assigned_date || ""}</Text></View>) : <Text style={styles.subtle}>No materials assigned yet.</Text>}</Section>
          <Section title="Quizzes">{report?.quizzes?.length ? report.quizzes.map((item, index) => <Detail key={index} label={item.title} content={`${item.score}/${item.total_marks} · ${item.percentage}%`} />) : <Text style={styles.subtle}>No quizzes attended yet.</Text>}</Section>
          <Section title="Technical tests">{report?.tests?.length ? report.tests.map((item, index) => <Detail key={index} label={item.title} content={`${value(item.score)}/${value(item.total_marks)} · ${item.percentage}%`} />) : <Text style={styles.subtle}>No tests attended yet.</Text>}</Section>
          <Section title="Fees"><Detail label="Course fee" content={money(fees.total_course_fee)} /><Detail label="Paid" content={money(fees.amount_paid)} /><Detail label="Balance" content={money(fees.pending_balance)} />{fees.payment_history?.map((item: any, index: number) => <View key={index} style={styles.listRow}><Text style={styles.rowTitle}>{money(item.amount)} · {item.payment_mode}</Text><Text style={styles.subtle}>{item.paid_at} · Balance {money(item.balance_after_payment)}</Text>{item.notes ? <Text style={styles.subtle}>{item.notes}</Text> : null}</View>)}</Section>
        </> : <Text style={styles.empty}>Your course reports will appear here after enrollment.</Text>}
      </ScrollView>}
    {busy && <View style={styles.busy}><ActivityIndicator color="#FFFFFF" /></View>}
    <Modal visible={!!preview} onRequestClose={() => setPreview(null)} animationType="slide">
      <View style={styles.previewScreen}><View style={styles.previewHeader}><Text style={styles.previewTitle} numberOfLines={1}>{preview?.title}</Text><Pressable onPress={() => setPreview(null)}><Ionicons name="close" size={26} color="#FFFFFF" /></Pressable></View>
        <ScrollView maximumZoomScale={3} minimumZoomScale={1} contentContainerStyle={styles.previewContent}>{preview?.pages.map((page, index) => <Image key={index} source={{ uri: page.image }} style={{ width: "100%", aspectRatio: page.width / page.height }} resizeMode="contain" />)}</ScrollView>
      </View>
    </Modal>
  </View>;
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: "#F5F7F7" }, header: { backgroundColor: "#173B42", paddingTop: 48, paddingBottom: 17, paddingHorizontal: 18, flexDirection: "row", alignItems: "center", gap: 14 }, back: { width: 36, height: 36, justifyContent: "center" }, kicker: { color: "#A4CDC5", fontSize: 10, fontWeight: "700" }, heading: { color: "#FFFFFF", fontSize: 22, fontWeight: "800" }, loading: { flex: 1 }, content: { padding: 16, gap: 12, paddingBottom: 36 }, error: { color: "#A32525", fontSize: 14 }, empty: { color: "#53646A", padding: 20, textAlign: "center" },
  certificateCard: { backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: "#DDE4E2", borderRadius: 8, padding: 16, gap: 3 }, cardTop: { flexDirection: "row", alignItems: "center", gap: 10, marginBottom: 9 }, courseName: { color: "#18363B", fontSize: 18, fontWeight: "800", flexShrink: 1 }, detail: { flexDirection: "row", justifyContent: "space-between", gap: 12, paddingVertical: 8, borderBottomWidth: 1, borderBottomColor: "#E9EEEC" }, detailLabel: { color: "#607177", fontSize: 13, flex: 1 }, detailValue: { color: "#20363B", fontSize: 13, fontWeight: "600", flex: 1, textAlign: "right" }, actions: { flexDirection: "row", gap: 10, marginTop: 10 }, action: { backgroundColor: "#227B67", borderRadius: 6, paddingHorizontal: 14, height: 39, flexDirection: "row", alignItems: "center", gap: 7 }, actionText: { color: "#FFFFFF", fontWeight: "700" }, secondaryAction: { borderColor: "#227B67", borderWidth: 1, borderRadius: 6, paddingHorizontal: 14, height: 39, flexDirection: "row", alignItems: "center", gap: 7 }, secondaryText: { color: "#227B67", fontWeight: "700" },
  tabs: { gap: 8 }, tab: { borderWidth: 1, borderColor: "#CAD8D3", borderRadius: 6, backgroundColor: "#FFFFFF", paddingHorizontal: 12, paddingVertical: 9 }, activeTab: { backgroundColor: "#227B67", borderColor: "#227B67" }, tabText: { color: "#345157", fontWeight: "600" }, activeTabText: { color: "#FFFFFF" }, reportIntro: { backgroundColor: "#E7F1ED", borderRadius: 8, padding: 17, gap: 5 }, subtle: { color: "#607177", fontSize: 12, lineHeight: 18 }, status: { color: "#227B67", fontWeight: "800", marginTop: 5 }, section: { backgroundColor: "#FFFFFF", borderColor: "#DDE4E2", borderWidth: 1, borderRadius: 8, padding: 15, gap: 3 }, sectionTitle: { color: "#18363B", fontSize: 15, fontWeight: "800", marginBottom: 9 }, listRow: { paddingVertical: 10, borderBottomColor: "#E9EEEC", borderBottomWidth: 1, gap: 3 }, rowTitle: { color: "#20363B", fontSize: 13, fontWeight: "700" }, busy: { position: "absolute", top: 0, bottom: 0, left: 0, right: 0, backgroundColor: "#0008", justifyContent: "center", alignItems: "center" }, previewScreen: { flex: 1, backgroundColor: "#203044" }, previewHeader: { paddingTop: 48, paddingHorizontal: 18, paddingBottom: 15, flexDirection: "row", justifyContent: "space-between", alignItems: "center", backgroundColor: "#102035" }, previewTitle: { color: "#FFFFFF", fontWeight: "700", fontSize: 16, flex: 1, marginRight: 12 }, previewContent: { padding: 12, gap: 12 },
});
