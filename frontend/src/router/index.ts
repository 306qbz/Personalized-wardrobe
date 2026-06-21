import { createRouter, createWebHistory, type RouteLocationNormalized } from "vue-router";
import { useAuthStore } from "@/stores/auth";

const LoginView = () => import("@/views/LoginView.vue");
const RegisterView = () => import("@/views/RegisterView.vue");
const ForgotPasswordView = () => import("@/views/ForgotPasswordView.vue");
const ResetPasswordView = () => import("@/views/ResetPasswordView.vue");
const HomeView = () => import("@/views/HomeView.vue");
const AccountView = () => import("@/views/AccountView.vue");
const WardrobeView = () => import("@/views/WardrobeView.vue");
const AddClothingView = () => import("@/views/AddClothingView.vue");
const QuickAddClothingView = () => import("@/views/QuickAddClothingView.vue");
const ConfirmClothingView = () => import("@/views/ConfirmClothingView.vue");
const EditClothingView = () => import("@/views/EditClothingView.vue");
const OutfitListView = () => import("@/views/OutfitListView.vue");
const OutfitCreateView = () => import("@/views/OutfitCreateView.vue");
const OutfitEditView = () => import("@/views/OutfitEditView.vue");
const WearTodayView = () => import("@/views/WearTodayView.vue");
const WearHistoryView = () => import("@/views/WearHistoryView.vue");
const RecommendView = () => import("@/views/RecommendView.vue");
const RecommendCandidateView = () => import("@/views/RecommendCandidateView.vue");
const InboxView = () => import("@/views/InboxView.vue");
const PlazaView = () => import("@/views/PlazaView.vue");
const PlazaDetailView = () => import("@/views/PlazaDetailView.vue");
const NotFoundView = () => import("@/views/NotFoundView.vue");

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/", name: "home", component: HomeView, meta: { requiresAuth: true } },
    { path: "/wardrobe", name: "wardrobe", component: WardrobeView, meta: { requiresAuth: true } },
    { path: "/wardrobe/add", name: "add-clothing", component: AddClothingView, meta: { requiresAuth: true } },
    { path: "/wardrobe/quick", name: "quick-add-clothing", component: QuickAddClothingView, meta: { requiresAuth: true } },
    { path: "/wardrobe/confirm/:id", name: "confirm-clothing", component: ConfirmClothingView, meta: { requiresAuth: true } },
    { path: "/wardrobe/:id/edit", name: "edit-clothing", component: EditClothingView, meta: { requiresAuth: true } },
    { path: "/outfits", name: "outfits", component: OutfitListView, meta: { requiresAuth: true } },
    { path: "/outfits/new", name: "outfit-new", component: OutfitCreateView, meta: { requiresAuth: true } },
    { path: "/outfits/:id/edit", name: "outfit-edit", component: OutfitEditView, meta: { requiresAuth: true } },
    { path: "/wear", name: "wear-today", component: WearTodayView, meta: { requiresAuth: true } },
    { path: "/wear/history", name: "wear-history", component: WearHistoryView, meta: { requiresAuth: true } },
    { path: "/recommend", name: "recommend", component: RecommendView, meta: { requiresAuth: true } },
    { path: "/recommend/candidate", name: "recommend-candidate", component: RecommendCandidateView, meta: { requiresAuth: true } },
    { path: "/login", name: "login", component: LoginView, meta: { guestOnly: true } },
    { path: "/register", name: "register", component: RegisterView, meta: { guestOnly: true } },
    { path: "/forgot-password", name: "forgot", component: ForgotPasswordView, meta: { guestOnly: true } },
    { path: "/reset-password", name: "reset", component: ResetPasswordView, meta: { guestOnly: true } },
    { path: "/account", name: "account", component: AccountView, meta: { requiresAuth: true } },
    { path: "/inbox", name: "inbox", component: InboxView, meta: { requiresAuth: true } },
    // Plaza (issue 13.2): browse + copy public outfits from other users.
    // Both routes require auth — even though the plaza is public data,
    // we always need to know who's browsing (for the rate limit on
    // POST /plaza/{id}/copy) and who's copying (the new items belong
    // to the caller's wardrobe).
    { path: "/plaza", name: "plaza", component: PlazaView, meta: { requiresAuth: true } },
    { path: "/plaza/:id", name: "plaza-detail", component: PlazaDetailView, meta: { requiresAuth: true } },
    // UX 审计 P2 B5:404 不再静默重定向。NotFoundView 弹 toast
    // "页面不存在,已回到首页" 然后 router.replace("/")。
    { path: "/:pathMatch(.*)*", name: "not-found", component: NotFoundView },
  ],
});

router.beforeEach(async (to: RouteLocationNormalized) => {
  const auth = useAuthStore();
  if (auth.user === null) {
    await auth.fetchMe();
  }
  if (to.meta.requiresAuth && !auth.user) {
    return { name: "login", query: { next: to.fullPath } };
  }
  if (to.meta.guestOnly && auth.user) {
    return { name: "home" };
  }
  return true;
});
