import { lazy, Suspense } from "react";
import { BrowserRouter as Router, Routes, Route } from "react-router-dom";
import { WalletProvider } from "./providers/WalletProvider";
import { ScrollToTop } from "./components/common/ScrollToTop";
import { ChainContext } from "./context/ChainContext.tsx";
import PrivateAppLayout from "./layout/PrivateAppLayout";

const AuthCallback = lazy(() => import("./components/auth/AuthCallback"));
const OAuthSignInPage = lazy(() => import("./components/Login"));
const LandingHome = lazy(() => import("./pages/Home/index.tsx"));
const Web3Dashboard = lazy(() => import("./pages/Dashboard/Web3Commerce"));
const NotFound = lazy(() => import("./pages/OtherPage/NotFound"));
const UserProfiles = lazy(() => import("./components/UserProfiles"));
const PublicCatalog = lazy(() => import("./pages/PublicOfferings/index.tsx").then((m) => ({ default: m.PublicCatalog })));
const PublicOfferingPage = lazy(() => import("./pages/PublicOfferings/index.tsx").then((m) => ({ default: m.PublicOfferingPage })));
const AssetDetail = lazy(() => import("./pages/AssetDetail/index.tsx"));
const PortfolioDashboard = lazy(() => import("./pages/PortfolioDashboard/index.tsx"));
const HoldingDetailPage = lazy(() => import("./pages/HoldingDetail/index.tsx"));
const TransactionHistory = lazy(() => import("./pages/TransactionHistory/index.tsx"));
const OfferingDrafts = lazy(() => import("./pages/OfferingDrafts/index.tsx"));
const CreatorApplication = lazy(() => import("./pages/CreatorApplication/index.tsx"));
const MyBidsPage = lazy(() => import("./pages/MyBids/index.tsx"));

export default function App() {
  const defaultChainId = import.meta.env.DEV ? 11155111 : 1;

  return (
    <WalletProvider>
      <ChainContext.Provider value={defaultChainId}>
        <Router>
          <ScrollToTop />
          <Suspense fallback={<div className="p-6 text-sm text-gray-500">Loading...</div>}>
            <Routes>
              <Route path="/" element={<OAuthSignInPage />} />
              <Route path="/auth/callback" element={<AuthCallback />} />
              <Route path="/explore" element={<PublicCatalog />} />
              <Route path="/offerings/:id" element={<PublicOfferingPage />} />

              <Route element={<PrivateAppLayout />}>
                <Route path="/dashboard" element={<LandingHome />} />
                <Route path="/offerings/drafts" element={<OfferingDrafts />} />
                <Route path="/bids" element={<MyBidsPage />} />
                <Route path="/creator-application" element={<CreatorApplication />} />
                <Route path="/asset/:id" element={<AssetDetail />} />
                <Route path="/portfolio" element={<PortfolioDashboard />} />
                <Route path="/holding/:id" element={<HoldingDetailPage />} />
                <Route path="/history" element={<TransactionHistory />} />
                <Route path="/web3-commerce" element={<Web3Dashboard />} />
                <Route path="/profile" element={<UserProfiles />} />
              </Route>

              <Route path="*" element={<NotFound />} />
            </Routes>
          </Suspense>
        </Router>
      </ChainContext.Provider>
    </WalletProvider>
  );
}
