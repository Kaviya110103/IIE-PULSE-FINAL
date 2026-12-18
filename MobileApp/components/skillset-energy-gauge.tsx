import { Ionicons } from "@expo/vector-icons";
import { useEffect, useRef } from "react";
import { Animated, View, Text } from "react-native";
import { practiceEnergyPercent } from "@/services/practiceLimit";

type Props = { unlockAt: string; now: number; compact?: boolean };

export function SkillsetEnergyGauge({ unlockAt, now, compact = false }: Props) {
  const percent = practiceEnergyPercent(unlockAt, now);
  const sweep = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    const animation = Animated.loop(Animated.timing(sweep, {
      toValue: 1, duration: 2400, useNativeDriver: true,
    }));
    animation.start();
    return () => animation.stop();
  }, [sweep]);

  return <View style={{ gap: 6, marginTop: compact ? 5 : 9 }}>
    <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 5 }}>
        <Ionicons name="battery-charging" size={compact ? 15 : 18} color="#80551B" />
        <Text style={{ color: "#80551B", fontSize: compact ? 11 : 12, fontWeight: "900" }}>ENERGY</Text>
      </View>
      <Text style={{ color: "#80551B", fontSize: compact ? 11 : 12, fontWeight: "900" }}>{Math.round(percent)}%</Text>
    </View>
    <View accessibilityRole="progressbar" accessibilityLabel="Energy recharge" accessibilityValue={{ min: 0, max: 100, now: Math.round(percent) }} style={{ height: compact ? 14 : 19, width: "100%", overflow: "hidden", borderRadius: 5, borderWidth: 1, borderColor: "#9D772F", backgroundColor: "#43351D" }}>
      <View style={{ height: "100%", width: `${percent}%`, overflow: "hidden", backgroundColor: "#F3BD45" }}>
        <Animated.View style={{ width: 46, height: "100%", backgroundColor: "#FFF0B4", opacity: .65, transform: [{ translateX: sweep.interpolate({ inputRange: [0, 1], outputRange: [-46, 280] }) }] }} />
      </View>
      <View pointerEvents="none" style={{ position: "absolute", inset: 0, flexDirection: "row", justifyContent: "space-evenly" }}>
        {[0, 1, 2].map(index => <View key={index} style={{ width: 2, height: "100%", backgroundColor: "#FFF8DC77" }} />)}
      </View>
    </View>
  </View>;
}
