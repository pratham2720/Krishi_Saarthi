import { useState, useEffect } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Input } from "@/components/ui/input";
import { Building2, FileText, ExternalLink, Calendar, IndianRupee, Filter, Search, CheckCircle2, Clock, AlertCircle, Wallet, GraduationCap, Shield, Gift, RefreshCw } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { logger } from "@/lib/logger";

interface Scheme {
    id: number;
    name: string;
    scheme_type: string;
    description: string;
    benefits: string;
    eligible_crops: string[];
    eligible_states: string[];
    min_land_acres: number;
    max_subsidy_amount: number | null;
    subsidy_percentage?: number;
    documents_required: string[];
    link: string;
    is_active: boolean;
    application_deadline?: string;
    match_score: number;
}

interface SchemesData {
    total_schemes: number;
    user_crops: string[];
    schemes: Scheme[];
    grouped: {
        subsidy: Scheme[];
        loan: Scheme[];
        insurance: Scheme[];
        grant: Scheme[];
        training: Scheme[];
    };
    tips: { icon: string; text: string }[];
}

const STATES = ['Punjab', 'Haryana', 'Uttar Pradesh', 'Maharashtra', 'Gujarat', 'Madhya Pradesh', 'Kerala'];
const SCHEME_TYPES = [
    { value: 'all', label: 'All Types', icon: Filter },
    { value: 'subsidy', label: 'Subsidies', icon: Gift },
    { value: 'loan', label: 'Loans', icon: Wallet },
    { value: 'insurance', label: 'Insurance', icon: Shield },
    { value: 'grant', label: 'Grants', icon: IndianRupee },
    { value: 'training', label: 'Training', icon: GraduationCap },
];

export function SchemeMatcher() {
    const [data, setData] = useState<SchemesData | null>(null);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [state, setState] = useState('Punjab');
    const [schemeType, setSchemeType] = useState('all');
    const [searchQuery, setSearchQuery] = useState('');
    const [expandedScheme, setExpandedScheme] = useState<number | null>(null);

    const fetchSchemes = async () => {
        setLoading(true);
        setError(null);
        try {
            const params = new URLSearchParams();
            if (state) params.append('state', state);
            if (schemeType !== 'all') params.append('type', schemeType);

            const response = await apiFetch(`/finance/schemes?${params.toString()}`);
            setData(response as SchemesData);
        } catch (err) {
            setError('Failed to load government schemes');
            logger.error('Failed to load government schemes', err);
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        fetchSchemes();
    }, [state, schemeType]);

    const getSchemeTypeIcon = (type: string) => {
        const typeConfig = SCHEME_TYPES.find(t => t.value === type);
        if (typeConfig) {
            const Icon = typeConfig.icon;
            return <Icon className="h-4 w-4" />;
        }
        return <FileText className="h-4 w-4" />;
    };

    const getSchemeTypeBadge = (type: string) => {
        const colors: Record<string, string> = {
            subsidy: 'bg-green-500/15 text-green-700 dark:text-green-300',
            loan: 'bg-blue-500/15 text-blue-700 dark:text-blue-300',
            insurance: 'bg-teal-500/15 text-teal-700 dark:text-teal-300',
            grant: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
            training: 'bg-orange-500/15 text-orange-700 dark:text-orange-300',
        };
        return colors[type] || 'bg-muted text-muted-foreground';
    };

    const getMatchScoreColor = (score: number) => {
        if (score >= 80) return 'text-green-600 dark:text-green-400';
        if (score >= 60) return 'text-amber-600 dark:text-amber-400';
        return 'text-muted-foreground';
    };

    const formatAmount = (amount: number | null) => {
        if (!amount) return 'Varies';
        return `₹${amount.toLocaleString('en-IN')}`;
    };

    const filteredSchemes = data?.schemes.filter(scheme => {
        if (!searchQuery) return true;
        return scheme.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
            scheme.description.toLowerCase().includes(searchQuery.toLowerCase());
    }) || [];

    return (
        <div className="p-2 sm:p-4 md:p-6 space-y-6">
            {/* Header */}
            <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
                <div>
                    <h1 className="text-2xl font-bold flex items-center gap-2">
                        <Building2 className="h-6 w-6 text-primary" />
                        Government Schemes
                    </h1>
                    <p className="text-muted-foreground">
                        Find eligible subsidies, loans, and support programs for your farm
                    </p>
                </div>

                <Button variant="outline" onClick={fetchSchemes} disabled={loading}>
                    <RefreshCw className={`h-4 w-4 mr-2 ${loading ? 'animate-spin' : ''}`} />
                    Refresh
                </Button>
            </div>

            {/* Filters */}
            <Card>
                <CardContent className="p-4">
                    <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
                        <div>
                            <label className="text-sm font-medium mb-1 block">State</label>
                            <Select value={state} onValueChange={setState}>
                                <SelectTrigger>
                                    <SelectValue />
                                </SelectTrigger>
                                <SelectContent>
                                    {STATES.map(s => (
                                        <SelectItem key={s} value={s}>{s}</SelectItem>
                                    ))}
                                </SelectContent>
                            </Select>
                        </div>

                        <div>
                            <label className="text-sm font-medium mb-1 block">Type</label>
                            <Select value={schemeType} onValueChange={setSchemeType}>
                                <SelectTrigger>
                                    <SelectValue />
                                </SelectTrigger>
                                <SelectContent>
                                    {SCHEME_TYPES.map(t => (
                                        <SelectItem key={t.value} value={t.value}>{t.label}</SelectItem>
                                    ))}
                                </SelectContent>
                            </Select>
                        </div>

                        <div className="md:col-span-2">
                            <label className="text-sm font-medium mb-1 block">Search</label>
                            <div className="relative">
                                <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                                <Input
                                    placeholder="Search schemes..."
                                    value={searchQuery}
                                    onChange={(e) => setSearchQuery(e.target.value)}
                                    className="pl-9"
                                />
                            </div>
                        </div>
                    </div>
                </CardContent>
            </Card>

            {/* Stats */}
            {data && (
                <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
                    <Card className="bg-gradient-to-br from-green-50 to-green-100 dark:from-green-950/50 dark:to-green-900/20 border-green-200 dark:border-green-800/40">
                        <CardContent className="p-4 text-center">
                            <div className="text-2xl font-bold text-green-700 dark:text-green-300">{data.grouped.subsidy.length}</div>
                            <div className="text-sm text-green-600 dark:text-green-400">Subsidies</div>
                        </CardContent>
                    </Card>
                    <Card className="bg-gradient-to-br from-blue-50 to-blue-100 dark:from-blue-950/50 dark:to-blue-900/20 border-blue-200 dark:border-blue-800/40">
                        <CardContent className="p-4 text-center">
                            <div className="text-2xl font-bold text-blue-700 dark:text-blue-300">{data.grouped.loan.length}</div>
                            <div className="text-sm text-blue-600 dark:text-blue-400">Loans</div>
                        </CardContent>
                    </Card>
                    <Card className="bg-gradient-to-br from-teal-50 to-teal-100 dark:from-teal-950/50 dark:to-teal-900/20 border-teal-200 dark:border-teal-800/40">
                        <CardContent className="p-4 text-center">
                            <div className="text-2xl font-bold text-teal-700 dark:text-teal-300">{data.grouped.insurance.length}</div>
                            <div className="text-sm text-teal-600 dark:text-teal-400">Insurance</div>
                        </CardContent>
                    </Card>
                    <Card className="bg-gradient-to-br from-amber-50 to-amber-100 dark:from-amber-950/50 dark:to-amber-900/20 border-amber-200 dark:border-amber-800/40">
                        <CardContent className="p-4 text-center">
                            <div className="text-2xl font-bold text-amber-700 dark:text-amber-300">{data.grouped.grant.length}</div>
                            <div className="text-sm text-amber-600 dark:text-amber-400">Grants</div>
                        </CardContent>
                    </Card>
                    <Card className="bg-gradient-to-br from-orange-50 to-orange-100 dark:from-orange-950/50 dark:to-orange-900/20 border-orange-200 dark:border-orange-800/40">
                        <CardContent className="p-4 text-center">
                            <div className="text-2xl font-bold text-orange-700 dark:text-orange-300">{data.total_schemes}</div>
                            <div className="text-sm text-orange-600 dark:text-orange-400">Total</div>
                        </CardContent>
                    </Card>
                </div>
            )}

            {error && (
                <Card className="border-red-500/30 bg-red-500/10">
                    <CardContent className="p-4 flex items-center gap-2 text-red-600 dark:text-red-400">
                        <AlertCircle className="h-5 w-5" />
                        {error}
                    </CardContent>
                </Card>
            )}

            {/* Schemes List */}
            <div className="space-y-4">
                {filteredSchemes.map(scheme => (
                    <Card key={scheme.id} className="overflow-hidden hover:shadow-md transition-shadow">
                        <CardContent className="p-0">
                            {/* Scheme Header */}
                            <div
                                className="p-4 cursor-pointer"
                                onClick={() => setExpandedScheme(expandedScheme === scheme.id ? null : scheme.id)}
                            >
                                <div className="flex items-start justify-between gap-4">
                                    <div className="flex-1">
                                        <div className="flex items-center gap-2 mb-2">
                                            <Badge className={getSchemeTypeBadge(scheme.scheme_type)}>
                                                {getSchemeTypeIcon(scheme.scheme_type)}
                                                <span className="ml-1 capitalize">{scheme.scheme_type}</span>
                                            </Badge>
                                            {scheme.application_deadline && (
                                                <Badge variant="outline" className="flex items-center gap-1">
                                                    <Clock className="h-3 w-3" />
                                                    Deadline: {new Date(scheme.application_deadline).toLocaleDateString()}
                                                </Badge>
                                            )}
                                        </div>

                                        <h3 className="text-lg font-semibold">{scheme.name}</h3>
                                        <p className="text-sm text-muted-foreground mt-1">{scheme.description}</p>

                                        {scheme.benefits && (
                                            <p className="text-sm text-green-700 dark:text-green-400 mt-2 font-medium">
                                                💰 {scheme.benefits}
                                            </p>
                                        )}
                                    </div>

                                    <div className="text-right">
                                        <div className={`text-2xl font-bold ${getMatchScoreColor(scheme.match_score)}`}>
                                            {scheme.match_score}%
                                        </div>
                                        <div className="text-xs text-muted-foreground">match score</div>
                                    </div>
                                </div>
                            </div>

                            {/* Expanded Details */}
                            {expandedScheme === scheme.id && (
                                <div className="border-t border-border bg-muted/40 p-4 space-y-4">
                                    <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                                        <div>
                                            <div className="text-sm font-medium text-muted-foreground">Max Benefit</div>
                                            <div className="text-lg font-semibold">
                                                {scheme.subsidy_percentage
                                                    ? `${scheme.subsidy_percentage}% subsidy`
                                                    : formatAmount(scheme.max_subsidy_amount)
                                                }
                                            </div>
                                        </div>

                                        <div>
                                            <div className="text-sm font-medium text-muted-foreground">Eligible Crops</div>
                                            <div className="flex flex-wrap gap-1 mt-1">
                                                {scheme.eligible_crops.length > 0
                                                    ? scheme.eligible_crops.map(crop => (
                                                        <Badge key={crop} variant="secondary" className="text-xs">{crop}</Badge>
                                                    ))
                                                    : <span className="text-sm">All crops eligible</span>
                                                }
                                            </div>
                                        </div>

                                        <div>
                                            <div className="text-sm font-medium text-muted-foreground">Eligible States</div>
                                            <div className="flex flex-wrap gap-1 mt-1">
                                                {scheme.eligible_states.length > 0
                                                    ? scheme.eligible_states.slice(0, 3).map(s => (
                                                        <Badge key={s} variant="secondary" className="text-xs">{s}</Badge>
                                                    ))
                                                    : <span className="text-sm">All India</span>
                                                }
                                            </div>
                                        </div>
                                    </div>

                                    <div>
                                        <div className="text-sm font-medium text-muted-foreground mb-2">Documents Required</div>
                                        <div className="flex flex-wrap gap-2">
                                            {scheme.documents_required.map((doc, i) => (
                                                <div key={i} className="flex items-center gap-1 text-sm bg-background text-foreground px-2.5 py-1 rounded border border-border">
                                                    <CheckCircle2 className="h-3 w-3 text-green-500" />
                                                    {doc}
                                                </div>
                                            ))}
                                        </div>
                                    </div>

                                    {scheme.link && (
                                        <Button asChild className="w-full md:w-auto">
                                            <a href={scheme.link} target="_blank" rel="noopener noreferrer">
                                                <ExternalLink className="h-4 w-4 mr-2" />
                                                Apply Now
                                            </a>
                                        </Button>
                                    )}
                                </div>
                            )}
                        </CardContent>
                    </Card>
                ))}
            </div>

            {/* Tips */}
            {data?.tips && (
                <Card>
                    <CardHeader>
                        <CardTitle className="text-lg">💡 Application Tips</CardTitle>
                    </CardHeader>
                    <CardContent className="space-y-2">
                        {data.tips.map((tip, i) => (
                            <div key={i} className="flex items-start gap-2 text-sm">
                                <span>{tip.icon}</span>
                                <span>{tip.text}</span>
                            </div>
                        ))}
                    </CardContent>
                </Card>
            )}
        </div>
    );
}
