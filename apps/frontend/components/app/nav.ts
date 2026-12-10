import {
  Activity, AlertTriangle, Boxes, BriefcaseBusiness, CalendarRange, ClipboardCheck, FileText, GitFork, Landmark,
  LayoutDashboard, Layers, Plug, Recycle, Server, Settings, ShieldAlert, ShieldCheck, Target, Wrench, Archive,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  title: string;
  href: string;
  icon: LucideIcon;
}
export interface NavGroup {
  label: string;
  items: NavItem[];
}

export const NAV: NavGroup[] = [
  { label: "Assess", items: [
    { title: "Overview", href: "/overview", icon: LayoutDashboard },
    { title: "Technology Inventory", href: "/inventory", icon: Boxes },
    { title: "Applications", href: "/applications", icon: Layers },
    { title: "Infrastructure", href: "/infrastructure", icon: Server },
    { title: "Legacy Technology", href: "/legacy", icon: Archive },
    { title: "Vulnerabilities", href: "/vulnerabilities", icon: ShieldAlert },
    { title: "Dependency Explorer", href: "/dependencies", icon: GitFork },
    { title: "Business Context", href: "/business-context", icon: BriefcaseBusiness },
  ]},
  { label: "Risk & treatment", items: [
    { title: "Risk Register", href: "/risks", icon: AlertTriangle },
    { title: "Security Controls", href: "/controls", icon: ShieldCheck },
    { title: "Treatment Plans", href: "/treatments", icon: Wrench },
    { title: "Rationalisation", href: "/rationalisation", icon: Recycle },
    { title: "Reduction Targets", href: "/targets", icon: Target },
    { title: "Modernisation Roadmap", href: "/roadmap", icon: CalendarRange },
  ]},
  { label: "Governance", items: [
    { title: "Regulatory Frameworks", href: "/regulatory", icon: Landmark },
    { title: "Compliance Evidence", href: "/evidence", icon: ClipboardCheck },
    { title: "Reports", href: "/reports", icon: FileText },
    { title: "Activity", href: "/activity", icon: Activity },
  ]},
  { label: "Platform", items: [
    { title: "Integrations", href: "/integrations", icon: Plug },
    { title: "Settings", href: "/settings", icon: Settings },
  ]},
];

export const ALL_NAV = NAV.flatMap((g) => g.items);
