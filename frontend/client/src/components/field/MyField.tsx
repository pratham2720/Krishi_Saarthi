import { useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useTranslation } from "@/hooks/useTranslation";
import MapView from "./MapView";

export function MyField() {
  const { t } = useTranslation();
  const [selectedCrop, setSelectedCrop] = useState("");
  const [selectedIrrigation, setSelectedIrrigation] = useState("");
  const [selectedSoil, setSelectedSoil] = useState("");

  const crops = [
    { value: "rice", label: "Rice / चावल / അരി" },
    { value: "coconut", label: "Coconut / नारियल / തേങ്ങ" },
    { value: "banana", label: "Banana / केला / വാഴപ്പഴം" },
    { value: "black_pepper", label: "Black Pepper / काली मिर्च / കുരുമുളക്" },
    { value: "cardamom", label: "Cardamom / इलायची / ഏലക്ക" },
    { value: "coffee", label: "Coffee / कॉफ़ी / കോഫി" },
    { value: "tea", label: "Tea / चाय / ചായ" },
    { value: "rubber", label: "Rubber / रबड़ / റബ്ബർ" },
    { value: "arecanut", label: "Arecanut / सुपारी / അടക്ക" },
    { value: "tapioca", label: "Tapioca / कसावा / കപ്പ" },
    { value: "ginger", label: "Ginger / अदरक / ഇഞ്ചി" },
    { value: "turmeric", label: "Turmeric / हल्दी / മഞ്ഞൾ" },
  ];

  const soilTypes = [
    { value: "loamy", label: "Loamy / दोमट / ലോമി" },
    { value: "clay", label: "Clay / मिट्टी / മണ്ണ്" },
    { value: "laterite", label: "Laterite / लेटराइट / ലാറ്ററൈറ്റ്" },
    { value: "sandy", label: "Sandy / रेतीला / മണൽ" },
    { value: "peaty", label: "Peaty / पीटी / പീറ്റി" },
  ];

  const irrigationTypes = [
    { value: "drip", label: "Drip / ड्रिप / ഡ്രിപ്പ്" },
    { value: "sprinkler", label: "Sprinkler / स्प्रिंकलर / സ്‌പ്രിങ്ക്ലർ" },
    { value: "flood", label: "Flood / बाढ़ / വെള്ളപ്പൊക്കം" },
    { value: "manual", label: "Manual / मैनुअल / മാനുവൽ" },
    { value: "basin", label: "Basin / बेसिन / ബേസിൻ" },
  ];

  return (
    <div className="space-y-6 animate-in fade-in duration-500 pb-10">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-foreground">
          {t("my_field")}
        </h1>
        <p className="text-sm text-muted-foreground mt-1">
          Draw your field boundary on the map and configure crop details for satellite and ML analysis.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Interactive Field Boundary Map */}
        <Card className="lg:col-span-8 overflow-hidden">
          <CardContent className="p-4">
            <MapView
              cropType={selectedCrop}
              soilType={selectedSoil}
              irrigationType={selectedIrrigation}
            />
          </CardContent>
        </Card>

        {/* Field Metadata & Drawing Controls */}
        <Card className="lg:col-span-4">
          <CardHeader className="pb-3 border-b border-border">
            <CardTitle className="text-lg flex items-center gap-2">
              <span className="material-symbols-outlined text-primary">tune</span>
              Field Configuration
            </CardTitle>
          </CardHeader>
          <CardContent className="p-5 space-y-4">
            <div className="space-y-2">
              <label className="text-sm font-medium text-foreground">{t("crop_type")}</label>
              <Select value={selectedCrop} onValueChange={setSelectedCrop}>
                <SelectTrigger data-testid="select-crop-type" className="bg-background">
                  <SelectValue placeholder={t("select_crop")} />
                </SelectTrigger>
                <SelectContent>
                  {crops.map((crop) => (
                    <SelectItem key={crop.value} value={crop.value}>{crop.label}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-2">
              <label className="text-sm font-medium text-foreground">{t("soil_type")}</label>
              <Select value={selectedSoil} onValueChange={setSelectedSoil}>
                <SelectTrigger data-testid="select-soil-type" className="bg-background">
                  <SelectValue placeholder={t("soil_placeholder")} />
                </SelectTrigger>
                <SelectContent>
                  {soilTypes.map((soil) => (
                    <SelectItem key={soil.value} value={soil.value}>{soil.label}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-2">
              <label className="text-sm font-medium text-foreground">{t("irrigation_type")}</label>
              <Select value={selectedIrrigation} onValueChange={setSelectedIrrigation}>
                <SelectTrigger data-testid="select-irrigation-type" className="bg-background">
                  <SelectValue placeholder={t("irrigation_placeholder")} />
                </SelectTrigger>
                <SelectContent>
                  {irrigationTypes.map((item) => (
                    <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="p-3 rounded-lg bg-muted/60 border border-border text-xs text-muted-foreground space-y-1">
              <p className="font-medium text-foreground">How to map your field:</p>
              <p>1. Click <strong>Start</strong> above the map.</p>
              <p>2. Click 3 or more boundary points on the map.</p>
              <p>3. Click <strong>Finish</strong>, enter a Field Name, and save.</p>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
