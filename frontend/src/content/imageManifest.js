const commons = (file) => `https://commons.wikimedia.org/wiki/Special:FilePath/${encodeURIComponent(file)}?width=1200`;

// Wikimedia Commons entries below were checked for subject identity and a
// reusable license or public-domain declaration on 2026-12-05. If a remote
// image fails at runtime, the component still renders a local CSS fallback.
export const IMAGE_MANIFEST = {
  destinations: {
    jaipur: {
      name: "Jaipur",
      description: "The Pink City, known for its forts, palaces and historic urban fabric.",
      image: commons("Hawa Mahal in Jaipur India.jpg"),
      source: "Wikimedia Commons",
      attribution: "Wander-earth / Wikimedia Commons · CC BY-SA 4.0",
      sourceUrl: "https://commons.wikimedia.org/wiki/File:Hawa_Mahal_in_Jaipur_India.jpg",
      verified: true,
      alt: "Hawa Mahal in Jaipur",
    },
    delhi: {
      name: "Delhi",
      description: "India's capital region, with major memorials, historic quarters and museums.",
      image: commons("India Gate, New Delhi.jpg"),
      source: "Wikimedia Commons",
      attribution: "Yann Forget / Wikimedia Commons · CC BY-SA 3.0",
      sourceUrl: "https://commons.wikimedia.org/wiki/File:India_Gate,_New_Delhi.jpg",
      verified: true,
      alt: "India Gate in New Delhi",
    },
    agra: {
      name: "Agra",
      description: "A historic city on the Yamuna, home to the Taj Mahal and Agra Fort.",
      image: commons("The Taj Mahal , Agra.jpg"),
      source: "Wikimedia Commons",
      attribution: "Shubham Bhauka / Wikimedia Commons · CC BY-SA 3.0",
      sourceUrl: "https://commons.wikimedia.org/wiki/File:The_Taj_Mahal,_Agra.jpg",
      verified: true,
      alt: "The Taj Mahal in Agra",
    },
    goa: {
      name: "Goa",
      description: "A coastal state with beaches, historic churches and Portuguese-influenced heritage.",
      image: commons("Goa Beach - Baga Beach.jpg"),
      source: "Wikimedia Commons",
      attribution: "Aneesh Prabhu / Wikimedia Commons · CC BY-SA 4.0",
      sourceUrl: "https://commons.wikimedia.org/wiki/File:Goa_Beach_-_Baga_Beach.jpg",
      verified: true,
      alt: "Baga Beach in Goa",
    },
    manali: {
      name: "Manali",
      description: "A Himalayan destination associated with mountain landscapes, temples and valleys.",
      image: commons("Mountains of Manali.jpg"),
      source: "Wikimedia Commons",
      attribution: "Sspratham / Wikimedia Commons · CC BY-SA 4.0",
      sourceUrl: "https://commons.wikimedia.org/wiki/File:Mountains_of_Manali.jpg",
      verified: true,
      alt: "Snowy mountains in Manali",
    },
    udaipur: {
      name: "Udaipur",
      description: "The City of Lakes, recognized for its palaces, lakefronts and Mewar heritage.",
      image: commons("Lake view of City Palace (Udaipur), Rajasthan, India -2.jpg"),
      source: "Wikimedia Commons",
      attribution: "Honzasoukup / Wikimedia Commons · Public domain",
      sourceUrl: "https://commons.wikimedia.org/wiki/File:Lake_view_of_City_Palace_(Udaipur),_Rajasthan,_India_-2.jpg",
      verified: true,
      alt: "Udaipur City Palace viewed from Lake Pichola",
    },
    varanasi: {
      name: "Varanasi",
      description: "An ancient city on the Ganges, known for its ghats and living cultural traditions.",
      image: commons("Varanasi Ghats.jpg"),
      source: "Wikimedia Commons",
      attribution: "Seema Sareen / Wikimedia Commons · CC BY-SA 4.0",
      sourceUrl: "https://commons.wikimedia.org/wiki/File:Varanasi_Ghats.jpg",
      verified: true,
      alt: "Ghats along the Ganges in Varanasi",
    },
  },
  attractions: {
    "hawa mahal": { image: commons("Hawa Mahal in Jaipur India.jpg"), alt: "Hawa Mahal in Jaipur", sourceUrl: "https://commons.wikimedia.org/wiki/File:Hawa_Mahal_in_Jaipur_India.jpg", attribution: "Wander-earth / Wikimedia Commons · CC BY-SA 4.0" },
    "taj mahal": { image: commons("The Taj Mahal , Agra.jpg"), alt: "The Taj Mahal in Agra", sourceUrl: "https://commons.wikimedia.org/wiki/File:The_Taj_Mahal,_Agra.jpg", attribution: "Shubham Bhauka / Wikimedia Commons · CC BY-SA 3.0" },
    "india gate": { image: commons("India Gate, New Delhi.jpg"), alt: "India Gate in New Delhi", sourceUrl: "https://commons.wikimedia.org/wiki/File:India_Gate,_New_Delhi.jpg", attribution: "Yann Forget / Wikimedia Commons · CC BY-SA 3.0" },
    "baga beach": { image: commons("Goa Beach - Baga Beach.jpg"), alt: "Baga Beach in Goa", sourceUrl: "https://commons.wikimedia.org/wiki/File:Goa_Beach_-_Baga_Beach.jpg", attribution: "Aneesh Prabhu / Wikimedia Commons · CC BY-SA 4.0" },
    "amber fort": { image: commons("Amber Fort Jaipur Rajasthan.jpg"), alt: "Amber Fort in Jaipur", sourceUrl: "https://commons.wikimedia.org/wiki/File:Amber_Fort_Jaipur_Rajasthan.jpg", attribution: "LaxmanJangidMokhampura / Wikimedia Commons · CC BY-SA 4.0" },
    "udaipur city palace": { image: commons("Lake view of City Palace (Udaipur), Rajasthan, India -2.jpg"), alt: "Udaipur City Palace viewed from Lake Pichola", sourceUrl: "https://commons.wikimedia.org/wiki/File:Lake_view_of_City_Palace_(Udaipur),_Rajasthan,_India_-2.jpg", attribution: "Honzasoukup / Wikimedia Commons · Public domain" },
    "dashashwamedh ghat": { image: commons("Dashashwamedh Ghat, Varanasi.jpg"), alt: "Dashashwamedh Ghat in Varanasi", sourceUrl: "https://commons.wikimedia.org/wiki/File:Dashashwamedh_Ghat,_Varanasi.jpg", attribution: "Vrinda / Wikimedia Commons · CC BY-SA 3.0" },
  },
};

export function destinationImage(name) {
  return IMAGE_MANIFEST.destinations[String(name || "").trim().toLowerCase()] || null;
}

export function attractionImage(name, destination) {
  const normalized = String(name || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
  const aliases = {
    "hawa mahal jaipur": "hawa mahal",
    "taj mahal agra": "taj mahal",
    "india gate new delhi": "india gate",
    "baga beach goa": "baga beach",
  };
  const destinationKey = String(destination || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
  const contextualKey = destinationKey ? `${destinationKey} ${normalized}` : normalized;
  return IMAGE_MANIFEST.attractions[contextualKey]
    || IMAGE_MANIFEST.attractions[aliases[normalized] || normalized]
    || null;
}
