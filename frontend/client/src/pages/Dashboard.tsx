import { useState, useMemo, useEffect, useCallback, useRef } from 'react';
import { FieldReport } from '@/components/field/FieldReport';
import { MyField } from '@/components/field/MyField';
import { DataAnalytics } from '@/components/analytics/DataAnalytics';
import ChatBot from '@/components/chat/ChatBot';
import { Pest } from '@/components/field/Pest';
import { FieldLog } from '@/components/field/FieldLog';
import { FieldAlerts } from '@/components/field/FieldAlerts';
import { CostCalculator } from "@/components/finance/CostCalculator";
import { PnLDashboard } from "@/components/finance/PnLDashboard";
import { apiFetch } from "@/lib/api";
import { logger } from "@/lib/logger";
import { SeasonCalendar } from "@/components/planning/SeasonCalendar";
import { InventoryTracker } from "@/components/planning/InventoryTracker";
import { LaborManager } from "@/components/planning/LaborManager";
import { EquipmentScheduler } from "@/components/planning/EquipmentScheduler";
import { IrrigationScheduler } from "@/components/field/IrrigationScheduler";
import { YieldPrediction } from "@/components/field/YieldPrediction";
import { RotationPlanner } from "@/components/planning/RotationPlanner";
import { MarketPrices } from "@/components/finance/MarketPrices";
import { PriceForecast } from "@/components/finance/PriceForecast";
import { SchemeMatcher } from "@/components/finance/SchemeMatcher";
import { InsuranceClaims } from "@/components/finance/InsuranceClaims";
import { HomeDashboard } from "@/components/dashboard/HomeDashboard";
import { useAuth } from "@/context/AuthContext";
import { useTheme } from "@/components/layout/ThemeProvider";
import { cn } from "@/lib/utils";


// Navigation items configuration with grouping
const navItems = [
  // Core
  { id: 'home', label: 'Dashboard', icon: 'dashboard' },
  { id: 'my-field', label: 'My Field', icon: 'grass' },
  { id: 'field-report', label: 'Field Report', icon: 'monitoring' },
  { id: 'data-analytics', label: 'Analytics', icon: 'query_stats' },
  // Field Operations
  { id: 'field-log', label: 'Field Log', icon: 'event_note' },
  { id: 'pest', label: 'Pest Detection', icon: 'bug_report' },
  { id: 'irrigation', label: 'Irrigation', icon: 'water_drop' },
  { id: 'yield-prediction', label: 'Yield Prediction', icon: 'trending_up' },
  { id: 'alerts', label: 'Alerts', icon: 'notifications' },
  // Planning
  { id: 'season-calendar', label: 'Season Calendar', icon: 'calendar_month' },
  { id: 'rotation', label: 'Crop Rotation', icon: 'autorenew' },
  { id: 'inventory', label: 'Inventory', icon: 'inventory_2' },
  { id: 'labor', label: 'Labor', icon: 'groups' },
  { id: 'equipment', label: 'Equipment', icon: 'agriculture' },
  // Finance & Market
  { id: 'cost-calculator', label: 'Costs & Revenue', icon: 'calculate' },
  { id: 'pnl-dashboard', label: 'Profit & Loss', icon: 'pie_chart' },
  { id: 'market', label: 'Market Prices', icon: 'storefront' },
  { id: 'forecast', label: 'Price Forecast', icon: 'show_chart' },
  { id: 'schemes', label: 'Govt Schemes', icon: 'account_balance' },
  { id: 'insurance', label: 'Insurance', icon: 'shield' },
];

// Tab title mapping
const tabTitles: Record<string, string> = {
  'home': 'Dashboard Overview',
  'my-field': 'Field Management',
  'field-report': 'Field Report',
  'data-analytics': 'Data Analytics',
  'pest': 'Pest Detection',
  'field-log': 'Field Log',
  'cost-calculator': 'Cost Calculator',
  'pnl-dashboard': 'Profit & Loss',
  'season-calendar': 'Season Calendar',
  'inventory': 'Inventory Tracker',
  'labor': 'Labor Management',
  'equipment': 'Equipment Scheduler',
  'irrigation': 'Irrigation Scheduler',
  'yield-prediction': 'Yield Prediction',
  'rotation': 'Crop Rotation',
  'market': 'Market Prices',
  'forecast': 'Price Forecast',
  'schemes': 'Government Schemes',
  'insurance': 'Insurance Claims',
  'alerts': 'Field Alerts',
  'settings': 'Settings',
};

const validTabIds = new Set(navItems.map(item => item.id));

function getTabFromHash(): string {
  const hash = window.location.hash.replace('#', '');
  return validTabIds.has(hash) ? hash : 'home';
}

export default function Dashboard() {
  const [activeTab, setActiveTabState] = useState(getTabFromHash);
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);
  const [isMobileSearchOpen, setIsMobileSearchOpen] = useState(false);
  const [isSearchFocused, setIsSearchFocused] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const searchContainerRef = useRef<HTMLDivElement>(null);
  const { user, token, logout } = useAuth();
  const { resolvedTheme, setTheme } = useTheme();
  const [unreadAlertCount, setUnreadAlertCount] = useState(0);

  const setActiveTab = useCallback((tab: string) => {
    setActiveTabState(tab);
    setSearchQuery('');
    setIsSearchFocused(false);
    setIsMobileSearchOpen(false);
    window.history.pushState(null, '', `#${tab}`);
  }, []);

  // Close search dropdown on outside click or Escape
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (searchContainerRef.current && !searchContainerRef.current.contains(e.target as Node)) {
        setIsSearchFocused(false);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setIsSearchFocused(false);
        setIsMobileSearchOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, []);

  // Sync with browser back/forward
  useEffect(() => {
    const onHashChange = () => setActiveTabState(getTabFromHash());
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  // Fetch unread alert count
  useEffect(() => {
    if (!token) return;
    const fetchUnread = async () => {
      try {
        const alerts = await apiFetch<Array<{ is_read: boolean }>>('/field/alerts');
        setUnreadAlertCount(alerts.filter(a => !a.is_read).length);
      } catch {
        // Silently ignore - non-critical
      }
    };
    fetchUnread();
    const interval = setInterval(fetchUnread, 60_000); // Refresh every minute
    return () => clearInterval(interval);
  }, [token]);

  // Filter nav items based on search query
  const filteredNavItems = useMemo(() => {
    if (!searchQuery.trim()) return navItems;
    const q = searchQuery.toLowerCase();
    return navItems.filter(item =>
      item.label.toLowerCase().includes(q) ||
      item.id.toLowerCase().includes(q)
    );
  }, [searchQuery]);

  const renderTabContent = () => {
    switch (activeTab) {
      case 'home': return <HomeDashboard onNavigate={setActiveTab} />;
      case 'field-report': return <FieldReport />;
      case 'my-field': return <MyField />;
      case 'data-analytics': return <DataAnalytics />;
      case 'pest': return <Pest />
      case 'field-log': return <FieldLog />
      case 'cost-calculator': return <CostCalculator />
      case 'pnl-dashboard': return <PnLDashboard onNavigate={setActiveTab} />
      case 'season-calendar': return <SeasonCalendar />
      case 'inventory': return <InventoryTracker />
      case 'labor': return <LaborManager />
      case 'equipment': return <EquipmentScheduler />
      case 'irrigation': return <IrrigationScheduler />
      case 'yield-prediction': return <YieldPrediction />
      case 'rotation': return <RotationPlanner />
      case 'market': return <MarketPrices />
      case 'forecast': return <PriceForecast />
      case 'schemes': return <SchemeMatcher />
      case 'insurance': return <InsuranceClaims />
      case 'alerts': return <FieldAlerts />
      default: return <HomeDashboard onNavigate={setActiveTab} />;
    }
  };

  return (
    <div className="flex h-[100dvh] w-full overflow-hidden bg-background text-foreground font-sans transition-colors duration-200">
      {/* Mobile Menu Overlay */}
      {isMobileMenuOpen && (
        <div
          className="fixed inset-0 bg-black/50 z-40 lg:hidden"
          onClick={() => setIsMobileMenuOpen(false)}
        />
      )}

      {/* Sidebar - Stitch Design */}
      <aside className={cn(
        "fixed lg:static inset-y-0 left-0 z-50 w-64 flex-shrink-0 flex flex-col",
        "bg-card border-r border-border",
        "transform transition-transform duration-200 ease-in-out",
        isMobileMenuOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"
      )}>
        {/* Logo Section */}
        <div className="p-5 flex items-center justify-between gap-3 border-b border-border/50">
          <div className="flex items-center gap-3">
            <div className="size-10 rounded-lg bg-gradient-to-br from-primary to-emerald-600 flex items-center justify-center text-primary-foreground shadow-lg shadow-primary/25">
              <span className="material-symbols-outlined">agriculture</span>
            </div>
            <div>
              <h1 className="text-xl font-bold tracking-tight">KrishiSaarthi</h1>
              <p className="text-xs text-muted-foreground">Farm Management</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setIsMobileMenuOpen(false)}
            className="lg:hidden p-1.5 rounded-lg text-muted-foreground hover:text-foreground hover:bg-muted"
            aria-label="Close sidebar"
          >
            <span className="material-symbols-outlined text-xl">close</span>
          </button>
        </div>

        {/* Navigation */}
        <nav className="flex-1 px-3 py-3 space-y-1 overflow-y-auto">
          {navItems.map((item) => (
            <button
              key={item.id}
              onClick={() => {
                setActiveTab(item.id);
                setIsMobileMenuOpen(false);
              }}
              className={cn(
                "w-full flex items-center gap-3 px-3.5 py-2.5 rounded-lg font-medium text-sm transition-all duration-150",
                activeTab === item.id
                  ? "bg-primary/15 text-primary font-semibold"
                  : "text-muted-foreground hover:bg-muted hover:text-foreground"
              )}
            >
              <span className={cn(
                "material-symbols-outlined transition-colors",
                activeTab === item.id && "fill-1"
              )}>
                {item.icon}
              </span>
              {item.label}
            </button>
          ))}
        </nav>

        {/* User Profile & Logout Section */}
        <div className="p-4 border-t border-border flex flex-col gap-2">
          <div className="flex items-center gap-3 p-2 rounded-lg transition-colors">
            <div className="size-10 rounded-full bg-primary/20 flex items-center justify-center text-primary font-semibold">
              {user?.username?.charAt(0) || 'U'}
            </div>
            <div className="flex-1 min-w-0">
              <p className="text-sm font-medium truncate">{user?.username || 'User'}</p>
              <p className="text-xs text-muted-foreground truncate">{user?.email || 'user@example.com'}</p>
            </div>
          </div>
          <button 
            onClick={logout}
            className="w-full flex items-center justify-center gap-2 p-2 rounded-lg bg-destructive/10 text-destructive hover:bg-destructive/20 transition-colors mt-2 font-medium"
          >
            <span className="material-symbols-outlined text-sm">logout</span>
            Logout
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 flex flex-col h-full overflow-hidden relative">
        {/* Top Header */}
        <header className="h-14 sm:h-16 flex items-center justify-between gap-2 px-3 sm:px-4 md:px-8 bg-card/90 backdrop-blur-md border-b border-border sticky top-0 z-30 shrink-0">
          {/* Mobile Menu Button & Title */}
          <div className="flex items-center gap-2 min-w-0">
            <button
              className="lg:hidden p-2 -ml-1 rounded-lg text-muted-foreground hover:text-foreground hover:bg-muted transition-colors shrink-0"
              onClick={() => setIsMobileMenuOpen(true)}
              aria-label="Open menu"
            >
              <span className="material-symbols-outlined">menu</span>
            </button>

            <h2 className="text-base sm:text-lg font-semibold truncate">{tabTitles[activeTab] || 'Dashboard'}</h2>
          </div>

          {/* Header Actions */}
          <div className="flex items-center gap-2 sm:gap-3" ref={searchContainerRef}>
            {/* Search - Desktop Only */}
            <div className="relative hidden md:block">
              <span className="absolute left-3 top-1/2 -translate-y-1/2 material-symbols-outlined text-muted-foreground text-xl">search</span>
              <input
                className="w-64 pl-10 pr-8 py-2 bg-muted border border-border/60 rounded-full text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary/50 placeholder:text-muted-foreground"
                placeholder="Search pages, crops, reports..."
                type="text"
                value={searchQuery}
                onFocus={() => setIsSearchFocused(true)}
                onChange={(e) => {
                  setSearchQuery(e.target.value);
                  setIsSearchFocused(true);
                }}
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => setSearchQuery('')}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                  aria-label="Clear search"
                >
                  <span className="material-symbols-outlined text-base">close</span>
                </button>
              )}
              {/* Search results dropdown */}
              {isSearchFocused && searchQuery.trim() && filteredNavItems.length > 0 && (
                <div className="absolute top-full mt-1.5 left-0 w-full max-h-72 overflow-y-auto bg-popover text-popover-foreground border border-border rounded-lg shadow-xl z-50">
                  {filteredNavItems.map((item) => (
                    <button
                      key={item.id}
                      onClick={() => setActiveTab(item.id)}
                      className="w-full flex items-center gap-2.5 px-4 py-2.5 text-sm hover:bg-muted transition-colors text-left"
                    >
                      <span className="material-symbols-outlined text-base text-muted-foreground">{item.icon}</span>
                      {item.label}
                    </button>
                  ))}
                </div>
              )}
              {isSearchFocused && searchQuery.trim() && filteredNavItems.length === 0 && (
                <div className="absolute top-full mt-1.5 left-0 w-full bg-popover text-popover-foreground border border-border rounded-lg shadow-xl z-50 px-4 py-3 text-sm text-muted-foreground">
                  No results found
                </div>
              )}
            </div>

            {/* Mobile Search Button */}
            <button
              type="button"
              onClick={() => setIsMobileSearchOpen((prev) => !prev)}
              className="md:hidden p-2 rounded-lg text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
              aria-label="Toggle search"
            >
              <span className="material-symbols-outlined">search</span>
            </button>

            {/* Theme Switcher */}
            <button
              type="button"
              onClick={() => setTheme(resolvedTheme === 'dark' ? 'light' : 'dark')}
              className="p-2 rounded-lg text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
              aria-label="Toggle theme"
              title={resolvedTheme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
            >
              <span className="material-symbols-outlined">
                {resolvedTheme === 'dark' ? 'light_mode' : 'dark_mode'}
              </span>
            </button>

            {/* Notifications */}
            <button
              className="relative p-2 rounded-lg text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
              onClick={() => setActiveTab('alerts')}
              title="View alerts"
            >
              <span className="material-symbols-outlined">notifications</span>
              {unreadAlertCount > 0 && (
                <span className="absolute top-1 right-1 size-4 bg-destructive text-destructive-foreground text-[10px] font-bold rounded-full flex items-center justify-center">
                  {unreadAlertCount > 9 ? '9+' : unreadAlertCount}
                </span>
              )}
            </button>
          </div>
        </header>

        {/* Mobile Search Bar Drawer */}
        {isMobileSearchOpen && (
          <div className="md:hidden px-4 py-3 bg-card border-b border-border z-20 relative">
            <div className="relative">
              <span className="absolute left-3 top-1/2 -translate-y-1/2 material-symbols-outlined text-muted-foreground text-xl">search</span>
              <input
                className="w-full pl-10 pr-8 py-2 bg-muted border border-border/60 rounded-lg text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary/50"
                placeholder="Search pages..."
                type="text"
                autoFocus
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => setSearchQuery('')}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                >
                  <span className="material-symbols-outlined text-base">close</span>
                </button>
              )}
            </div>
            {searchQuery.trim() && (
              <div className="mt-2 max-h-48 overflow-y-auto bg-popover border border-border rounded-lg divide-y divide-border/40">
                {filteredNavItems.length > 0 ? filteredNavItems.map((item) => (
                  <button
                    key={item.id}
                    onClick={() => setActiveTab(item.id)}
                    className="w-full flex items-center gap-2 px-3 py-2 text-sm text-left hover:bg-muted"
                  >
                    <span className="material-symbols-outlined text-base text-muted-foreground">{item.icon}</span>
                    {item.label}
                  </button>
                )) : (
                  <p className="px-3 py-2 text-sm text-muted-foreground">No results found</p>
                )}
              </div>
            )}
          </div>
        )}

        {/* Dashboard Content - Scrollable */}
        <div className="flex-1 overflow-y-auto overflow-x-hidden p-3 sm:p-4 md:p-8 pb-36 lg:pb-24">
          {renderTabContent()}
        </div>

        {/* Mobile Bottom Navigation Bar */}
        <nav
          aria-label="Mobile quick navigation"
          className="lg:hidden shrink-0 border-t border-border bg-card/95 backdrop-blur-md px-1 pt-1.5 pb-[max(0.375rem,env(safe-area-inset-bottom))] grid grid-cols-5 gap-0.5 z-30"
        >
          {[
            { id: 'home', label: 'Home', icon: 'dashboard' },
            { id: 'my-field', label: 'Field', icon: 'grass' },
            { id: 'pest', label: 'Pest Scan', icon: 'bug_report' },
            { id: 'market', label: 'Market', icon: 'storefront' },
          ].map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setActiveTab(item.id)}
              className={cn(
                "flex flex-col items-center justify-center py-1 rounded-lg text-[11px] font-medium transition-colors",
                activeTab === item.id
                  ? "text-primary bg-primary/10 font-semibold"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <span className="material-symbols-outlined text-[20px]">{item.icon}</span>
              <span className="truncate max-w-full px-1">{item.label}</span>
            </button>
          ))}
          <button
            type="button"
            onClick={() => setIsMobileMenuOpen(true)}
            className="flex flex-col items-center justify-center py-1 rounded-lg text-[11px] font-medium text-muted-foreground hover:text-foreground transition-colors"
          >
            <span className="material-symbols-outlined text-[20px]">apps</span>
            <span>More</span>
          </button>
        </nav>
      </main>

      {/* ChatBot Floating */}
      <ChatBot />
    </div>
  );
}
