import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Pressable, SafeAreaView, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useFocusEffect } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { Picker } from '@react-native-picker/picker';
import api from '@/services/api';

type Row = {id:number; title:string; category:string; total:number; uploader:string; completed:boolean; deadline?:string | null};
type Result = {id:number; attempt_id:number; attempt_number:number; title:string; category:string; score:number; total:number; date:string; auto_submitted?:boolean; can_retake:boolean; in_progress:boolean; deadline?:string | null};
type Summary = {challenges:Row[]; results:Result[]; streak:number; completed:number};
type Detail = {id:number; title:string; completed:boolean; deadline?:string | null; answers?:number[]; questions:{question:string; options:string[]; selected:number; correct:number; explanation:string}[]};
const durations = [10,15,20,25,30];
const tabs = ['Aptitude','Grammar','Behaviour','Results'];
const accents: Record<string,string> = {Aptitude:'#186a75', Grammar:'#77509b', Behaviour:'#9b5326', Results:'#316942'};
const icons: Record<string,keyof typeof Ionicons.glyphMap> = {Aptitude:'calculator-outline', Grammar:'book-outline', Behaviour:'people-outline', Results:'ribbon-outline'};
export default function ChallengeScreen() {
  const [data,setData] = useState<Summary>();
  const [tab,setTab] = useState(tabs[0]);
  const [detail,setDetail] = useState<Detail>();
  const [answers,setAnswers] = useState<number[]>([]);
  const [durationById,setDurationById] = useState<Record<number,number>>({});
  const [retakeSelection,setRetakeSelection] = useState<number | null>(null);
  const [secondsLeft,setSecondsLeft] = useState(0);
  const [unread,setUnread] = useState<number[]>([]);
  const [focused,setFocused] = useState(false);
  const [error,setError] = useState('');
  const [busy,setBusy] = useState(false);
  const lock = useRef(false);
  const refresh = useCallback(async () => {
    const [list,inbox] = await Promise.all([api.get('daily-activity/'), api.get('daily-activity/inbox/')]);
    setData(list.data); setUnread(inbox.data.unread);
  },[]);
  useFocusEffect(useCallback(() => {
    setFocused(true);
    const load = () => refresh().catch(() => setError('Unable to load Daily Activity.'));
    load(); const timer = setInterval(load,30000);
    return () => {setFocused(false); clearInterval(timer);};
  },[refresh]));
  const visible = data?.challenges.filter(c => !c.completed && c.category === tab) || [];
  const seen = focused && !detail ? visible.filter(c => unread.includes(c.id)).map(c => c.id).join(',') : '';
  useEffect(() => {
    if (!seen) return;
    const ids = seen.split(',').map(Number);
    api.post('daily-activity/inbox/',{ids}).then(() => setUnread(old => old.filter(i => !ids.includes(i)))).catch(() => {});
  },[seen]);
  const run = async (fn:()=>Promise<void>) => {
    if (lock.current) return;
    lock.current=true; setBusy(true); setError('');
    try {await fn();} catch {setError('Request failed. Please try again.');}
    finally {lock.current=false; setBusy(false);}
  };
  const open = (id:number, attemptId?:number) => run(async () => {
    const r = await api.get('daily-activity/'+id+'/',{params:attemptId?{attempt_id:attemptId}:{}});
    setDetail({...r.data,id}); setAnswers(r.data.answers || Array(r.data.questions.length).fill(-1));
  });
  const begin = (row:Row | Result) => run(async () => {
    if (!row.deadline) await api.post(`daily-activity/${row.id}/start/`,{duration_minutes:durationById[row.id],retake:'attempt_id' in row});
    if ('attempt_id' in row) {
      setRetakeSelection(null);
      setDurationById(old=>({...old,[row.id]:0}));
    }
    const response = await api.get(`daily-activity/${row.id}/`);
    setDetail({...response.data,id:row.id});
    setAnswers(response.data.answers || Array(response.data.questions.length).fill(-1));
    await refresh();
  });
  useEffect(() => {
    if (!detail?.deadline || detail.completed) return;
    const tick = () => {
      const remaining = Math.max(0,Math.ceil((new Date(detail.deadline!).getTime()-Date.now())/1000));
      setSecondsLeft(remaining);
      if (remaining===0) {
        setDetail(undefined); setTab('Results');
        refresh().catch(() => setError('Unable to load the completed result.'));
      }
    };
    tick(); const timer=setInterval(tick,1000);
    return () => clearInterval(timer);
  },[detail?.deadline,detail?.completed,refresh]);
  const submit = () => run(async () => {
    await api.post('daily-activity/'+detail!.id+'/',{answers});
    setDetail(undefined); setTab('Results'); await refresh();
  });
  const button = (label:string,fn:()=>void,disabled=false) => <Pressable accessibilityRole="button" disabled={busy || disabled} onPress={fn} style={[s.button,(busy || disabled) && {opacity:0.5}]}><Text style={s.white}>{label}</Text></Pressable>;
  return <SafeAreaView style={{flex:1,backgroundColor:'#f5f7f6'}}><ScrollView contentContainerStyle={s.page}>
    <Text style={s.heading}>Daily Activity</Text>
    {data && <View style={s.streak}><View style={s.line}><Ionicons name="flame" color="#ffc372" size={24}/><Text style={s.white}>Challenge streak</Text></View>
      <Text style={s.score}>{data.streak}<Text style={s.denominator}> / 30</Text></Text>
      <View style={s.track}><View style={{height:7,width:`${data.streak/30*100}%`,backgroundColor:'#ffbd68'}} /></View>
      <Text style={s.streakNote}>{data.completed} challenges completed</Text></View>}
    <View style={s.tabs}>{tabs.map(t => <Pressable key={t} accessibilityRole="tab" accessibilityState={{selected:t===tab}} disabled={busy} onPress={() => {setTab(t);setDetail(undefined);}} style={[s.segment,t===tab && {backgroundColor:'#fff'}]}><Ionicons name={icons[t]} size={19} color={accents[t]} /><Text style={s.segmentLabel}>{t}</Text>{data?.challenges.some(c => c.category===t && unread.includes(c.id)) && <View accessibilityLabel="New challenges" style={s.dot}/>}</Pressable>)}</View>
    {!!error && <View><Text>{error}</Text>{button('Refresh',()=>run(refresh))}</View>}
    {detail ? <><View style={s.challengeHeading}><Text style={[s.title,s.challengeTitle]}>{detail.title}</Text>{!detail.completed && <View style={s.timer}><Ionicons name="time-outline" size={19} color="#174a36"/><Text style={s.timerText}>Time left: {Math.floor(secondsLeft/60)}:{String(secondsLeft%60).padStart(2,'0')}</Text></View>}</View>{detail.questions.map((q,i) => <View key={i} style={s.card}><Text style={s.title}>{i+1}. {q.question}</Text>
      {detail.completed ? <><Text style={{color:q.selected===q.correct?'#267548':'#ae3131'}}>Your answer: {q.selected<0?'Not answered':q.options[q.selected]}</Text><Text>Correct answer: {q.options[q.correct]}</Text><Text>{q.explanation}</Text></> :
        q.options.map((o,j) => <Pressable key={j} disabled={busy} accessibilityRole="radio" accessibilityState={{checked:answers[i]===j}} onPress={() => {const next=answers.map((v,k)=>k===i?j:v);setAnswers(next);api.patch(`daily-activity/${detail.id}/`,{answers:next}).catch(()=>{});}} style={[s.tab,answers[i]===j && s.selected]}><Text>{o}</Text></Pressable>)}</View>)}
      {!detail.completed && button('Submit challenge',submit,answers.includes(-1))}{button('Back',()=>setDetail(undefined))}</> :
      !data ? <Text>Loading challenges...</Text> : tab==='Results' ? <><Text style={s.title}>Results ({data.results.length})</Text>{!data.results.length && <Text>No results yet.</Text>}{data.results.map(r=><View key={r.attempt_id} style={[s.card,{borderLeftColor:accents[r.category],borderLeftWidth:4}]}><View style={s.line}><Ionicons name="ribbon-outline" size={19} color={accents.Results}/><Text style={s.meta}>{r.category} · {new Date(r.date).toLocaleDateString()} · Attempt {r.attempt_number}</Text></View><Text style={s.title}>{r.title}</Text><Text style={s.mark}>{r.score}/{r.total} marks</Text><Text>{r.score} correct · {r.total-r.score} incorrect</Text>{r.auto_submitted && <Text style={s.meta}>Time expired</Text>}<View style={s.resultActions}>{button('View result',()=>open(r.id,r.attempt_id))}{r.can_retake && button('Retake',()=>{setDurationById(old=>({...old,[r.id]:0}));setRetakeSelection(r.attempt_id);})}{r.in_progress && button('Continue Challenge',()=>begin(r))}</View>{r.can_retake && retakeSelection===r.attempt_id && <View style={s.retakeSetup}><View style={s.pickerWrap}><Text style={s.meta}>Choose retake duration</Text><Picker selectedValue={durationById[r.id] || 0} onValueChange={value=>setDurationById(old=>({...old,[r.id]:Number(value)}))} style={s.picker}><Picker.Item label="Select duration" value={0}/>{durations.map(value=><Picker.Item key={value} label={`${value} minutes`} value={value}/>)}</Picker></View><View style={s.resultActions}>{button('Start Retake',()=>begin(r),!durationById[r.id])}{button('Cancel',()=>setRetakeSelection(null))}</View></View>}</View>)}</> :
      <><Text style={s.title}>{tab} ({visible.length})</Text>{!visible.length && <Text>No pending challenges.</Text>}{visible.map(c=><View key={c.id} style={[s.card,{borderLeftColor:accents[tab],borderLeftWidth:4}]}><View style={s.line}><Ionicons name={icons[tab]} size={21} color={accents[tab]}/><Text style={[s.meta,{color:accents[tab]}]}>{tab}</Text></View><Text style={s.title}>{c.title}</Text><Text style={s.meta}>{c.uploader} · {c.total} questions</Text>{!c.deadline && <View style={s.pickerWrap}><Text style={s.meta}>Duration</Text><Picker selectedValue={durationById[c.id] || 0} onValueChange={value=>setDurationById(old=>({...old,[c.id]:Number(value)}))} style={s.picker}><Picker.Item label="Select duration" value={0}/>{durations.map(value=><Picker.Item key={value} label={`${value} minutes`} value={value}/>)}</Picker></View>}{button(c.deadline?'Continue Challenge':'Start Challenge',()=>begin(c),!c.deadline&&!durationById[c.id])}</View>)}</>}
  </ScrollView></SafeAreaView>;
}
const s=StyleSheet.create({
  page:{padding:18,gap:14},heading:{fontSize:24,fontWeight:'700'},title:{fontSize:17,fontWeight:'600'},
  card:{padding:16,gap:10,borderWidth:1,borderColor:'#d2ded7',backgroundColor:'#fff',borderRadius:8},
  streak:{padding:20,gap:10,backgroundColor:'#153c39',borderRadius:8},line:{flexDirection:'row',alignItems:'center',gap:8},
  score:{fontSize:36,fontWeight:'800',color:'white'},denominator:{fontSize:18,color:'#bbd3ce'},streakNote:{color:'#d4e4dc'},
  track:{height:7,backgroundColor:'#456762',borderRadius:4,overflow:'hidden'},tabs:{flexDirection:'row',backgroundColor:'#e3ebe6',borderRadius:8,padding:3},
  segment:{flex:1,minHeight:54,alignItems:'center',justifyContent:'center',gap:4,borderRadius:6},
  segmentLabel:{fontSize:12,color:'#253e36',fontWeight:'600'},dot:{position:'absolute',right:7,top:6,width:8,height:8,borderRadius:4,backgroundColor:'#288453'},
  meta:{fontSize:13,color:'#51635c'},mark:{fontSize:20,fontWeight:'700',color:'#305548'},
  tab:{padding:9,borderWidth:1,borderColor:'#b3c5ba',borderRadius:5},selected:{backgroundColor:'#d4eddc'},
  button:{backgroundColor:'#315e50',alignSelf:'flex-start',paddingHorizontal:14,paddingVertical:9,borderRadius:5},white:{color:'#fff',fontWeight:'600'},
  pickerWrap:{width:'100%',borderWidth:1,borderColor:'#b3c5ba',borderRadius:5,backgroundColor:'#fff',paddingHorizontal:8},picker:{width:'100%',color:'#253e36'},challengeHeading:{flexDirection:'row',alignItems:'flex-start',justifyContent:'space-between',gap:10},challengeTitle:{flex:1,flexShrink:1},timer:{flexDirection:'row',alignItems:'center',gap:7,marginLeft:'auto',padding:9,backgroundColor:'#e7f3ea',borderRadius:5},timerText:{color:'#174a36',fontWeight:'700',fontVariant:['tabular-nums']},resultActions:{flexDirection:'row',flexWrap:'wrap',gap:8},retakeSetup:{width:'100%',gap:10,borderTopWidth:1,borderTopColor:'#d2ded7',paddingTop:10}
});
