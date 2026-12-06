import type { MetadataRoute } from "next";

/** QA: /robots.txt used to return the app's HTML. Shop pages are public; accounts, admin and the marketplace are not. */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: "*",
      allow: "/",
      disallow: ["/admin", "/retailer", "/profile", "/wallet", "/bookings", "/favourites", "/login", "/signup", "/dashboard", "/welcome", "/market"],
    },
  };
}
