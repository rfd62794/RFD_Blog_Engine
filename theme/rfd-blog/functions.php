<?php
/**
 * RFD Blog child theme (parent: Twenty Twenty-Five).
 *
 * Adopts the RFD site kit v2.0.1 and maps post categories onto the two lanes
 * (consulting and building) so the end-of-post call to action shows the right one.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

/**
 * Site kit version vendored under assets/site-kit/ (see site-kit.lock there). Used as the cache-busting
 * version for the kit files, so a kit bump changes the URL.
 */
const RFD_BLOG_KIT_VERSION = '2.0.1';

/**
 * Shared site tokens for all four doors (Emerald accent), served by the consulting site.
 */
const RFD_BLOG_SITE_TOKENS_URL = 'https://rfditservices.com/site-tokens.css';

/**
 * Enqueue order matters: parent Twenty Twenty-Five stylesheet, then the kit (tokens, fonts, components,
 * doors), then the shared site-tokens.css, then this theme's style.css last, so the kit wins ties with
 * parent and core block styles.
 * The kit's theme toggle loads in the footer, deferred: without it (no JS) the theme follows the OS.
 */
add_action( 'wp_enqueue_scripts', 'rfd_blog_enqueue_styles' );
function rfd_blog_enqueue_styles() {
	$kit = get_stylesheet_directory_uri() . '/assets/site-kit/';

	wp_enqueue_style(
		'twentytwentyfive-style',
		get_template_directory_uri() . '/style.css',
		array(),
		wp_get_theme( 'twentytwentyfive' )->get( 'Version' )
	);
	$previous = 'twentytwentyfive-style';
	foreach ( array( 'tokens', 'fonts', 'components', 'doors' ) as $name ) {
		$handle = 'rfd-kit-' . $name;
		wp_enqueue_style( $handle, $kit . $name . '.css', array( $previous ), RFD_BLOG_KIT_VERSION );
		$previous = $handle;
	}
	// Shared four-doors tokens (Emerald, 2026-12-03 theme unification): the one deployed copy, loaded after the
	// kit as every door does (rfd62794/RFD_IT_Services_Site docs/four-doors.md). It defines only --site-* and
	// --nav-* tokens; style.css maps the kit's accent roles onto them. If it fails to load, the kit blue shows.
	// No version argument: the URL stays exactly the one the other doors load.
	wp_enqueue_style( 'rfd-site-tokens', RFD_BLOG_SITE_TOKENS_URL, array( $previous ), null );
	$previous = 'rfd-site-tokens';
	wp_enqueue_style(
		'rfd-blog-style',
		get_stylesheet_uri(),
		array( $previous ),
		wp_get_theme()->get( 'Version' )
	);
	wp_enqueue_script(
		'rfd-theme-toggle',
		$kit . 'theme-toggle.js',
		array(),
		RFD_BLOG_KIT_VERSION,
		array(
			'in_footer' => true,
			'strategy'  => 'defer',
		)
	);
}

/**
 * Map a category slug to its lane: 'consulting', 'building', or null.
 * Lists from the redesign plan's section 4.1, slugified.
 */
function rfd_lane( string $category_slug ): ?string {
	static $map = array(
		'contact-center'    => 'consulting',
		'convoso'           => 'consulting',
		'dnc-compliance'    => 'consulting',
		'dialer-ops'        => 'consulting',
		'sheets-automation' => 'consulting',
		'business-consulting' => 'consulting',
		'dev-notes'         => 'building',
		'games'             => 'building',
		'agents-automation' => 'building',
		'sessions'          => 'building',
		// Live category slugs (confirmed from the public REST API 2026-12-02): ai-automation, business-consulting,
		// contact-center, developer-life, game-development, uncategorized. 'uncategorized' is deliberately NOT mapped:
		// those posts get no lane call to action.
		'ai-automation'     => 'building',
		'game-development'  => 'building',
		'developer-life'    => 'building',
	);
	return $map[ $category_slug ] ?? null;
}

/**
 * Lane of a post's primary category (first category that maps).
 */
function rfd_post_lane( int $post_id ): ?string {
	$categories = get_the_category( $post_id );
	if ( ! $categories ) {
		return null;
	}
	foreach ( $categories as $category ) {
		$lane = rfd_lane( $category->slug );
		if ( null !== $lane ) {
			return $lane;
		}
	}
	return null;
}

/**
 * Resolve the 'lane' attribute on a core/query block to a category_name
 * slug list WP_Query accepts directly — term IDs are not stable across
 * environments, so the lane page templates carry slugs, not IDs.
 */
add_filter( 'query_loop_block_query_vars', 'rfd_blog_lane_query_vars', 10, 3 );
function rfd_blog_lane_query_vars( array $query, $block, $page ): array {
	$lane = $block->context['query']['lane'] ?? null;
	if ( null === $lane ) {
		return $query;
	}
	$lane_categories = array(
		'consulting' => array( 'contact-center', 'convoso', 'dnc-compliance', 'dialer-ops', 'sheets-automation', 'business-consulting' ),
		'building'   => array( 'dev-notes', 'games', 'agents-automation', 'sessions', 'ai-automation', 'game-development', 'developer-life' ),
	);
	if ( isset( $lane_categories[ $lane ] ) ) {
		$query['category_name'] = implode( ',', $lane_categories[ $lane ] );
	}
	return $query;
}

/**
 * Add lane-consulting / lane-building to <body> when the current post or
 * category archive maps to a lane (drives the lane-cta-* pattern visibility).
 */
add_filter( 'body_class', 'rfd_blog_body_class' );
function rfd_blog_body_class( array $classes ): array {
	$lane = null;
	if ( is_singular() ) {
		$lane = rfd_post_lane( get_the_ID() );
	} elseif ( is_category() ) {
		$queried = get_queried_object();
		if ( $queried instanceof WP_Term ) {
			$lane = rfd_lane( $queried->slug );
		}
	}
	if ( null !== $lane ) {
		$classes[] = 'lane-' . $lane;
	}
	return $classes;
}

/**
 * Add the lane class per post (lane-consulting or lane-building). Cards no longer colour by lane; the
 * class stays as a hook for the call to action and for custom CSS.
 */
add_filter( 'post_class', 'rfd_blog_post_class', 10, 3 );
function rfd_blog_post_class( array $classes, array $css_class, int $post_id ): array {
	$lane = rfd_post_lane( $post_id );
	if ( null !== $lane ) {
		$classes[] = 'lane-' . $lane;
	}
	return $classes;
}

/**
 * <body> carries rfd-base, the kit's element defaults.
 */
add_filter( 'body_class', 'rfd_blog_kit_body_class' );
function rfd_blog_kit_body_class( array $classes ): array {
	$classes[] = 'rfd-base';
	return $classes;
}

/**
 * Add kit classes to every matching tag in a block's HTML. Uses the core HTML API, so attributes and
 * markup are untouched apart from the class list.
 *
 * @param string   $html    Rendered block HTML.
 * @param array    $query   Tag processor query: array( 'tag_name' => ..., 'class_name' => ... ).
 * @param string[] $classes Classes to add.
 */
function rfd_blog_add_classes( string $html, array $query, array $classes ): string {
	$processor = new WP_HTML_Tag_Processor( $html );
	while ( $processor->next_tag( $query ) ) {
		foreach ( $classes as $class ) {
			$processor->add_class( $class );
		}
	}
	return $processor->get_updated_html();
}

/**
 * Category links (home pills, post cards) are kit tags: a.rfd-tag. On the posts home an accent "All"
 * tag comes first, as in the kit's blog layout.
 */
add_filter( 'render_block_core/categories', 'rfd_blog_render_categories' );
function rfd_blog_render_categories( string $html ): string {
	if ( is_home() ) {
		$all  = '<li class="cat-item cat-item-all"><a class="rfd-tag rfd-tag--accent" href="' . esc_url( home_url( '/' ) ) . '">All</a></li>';
		$html = (string) preg_replace_callback(
			'/<ul\b[^>]*>/',
			static function ( array $m ) use ( $all ): string {
				return $m[0] . $all;
			},
			$html,
			1
		);
	}
	return rfd_blog_add_classes( $html, array( 'tag_name' => 'a' ), array( 'rfd-tag' ) );
}

add_filter( 'render_block_core/post-terms', 'rfd_blog_render_post_terms' );
function rfd_blog_render_post_terms( string $html ): string {
	return rfd_blog_add_classes( $html, array( 'tag_name' => 'a' ), array( 'rfd-tag' ) );
}

/**
 * Pagination links become kit secondary buttons (page numbers too, current included).
 */
add_filter( 'render_block_core/query-pagination-previous', 'rfd_blog_render_pagination_link' );
add_filter( 'render_block_core/query-pagination-next', 'rfd_blog_render_pagination_link' );
function rfd_blog_render_pagination_link( string $html ): string {
	return rfd_blog_add_classes( $html, array( 'tag_name' => 'a' ), array( 'rfd-btn', 'rfd-btn--secondary', 'rfd-btn--sm' ) );
}

add_filter( 'render_block_core/query-pagination-numbers', 'rfd_blog_render_pagination_numbers' );
function rfd_blog_render_pagination_numbers( string $html ): string {
	// Real links only: the current-page span (keeps aria-current) and the dots span get no button classes.
	return rfd_blog_add_classes( $html, array( 'tag_name' => 'a', 'class_name' => 'page-numbers' ), array( 'rfd-btn', 'rfd-btn--secondary', 'rfd-btn--sm' ) );
}

/**
 * Search block: input and button take the kit form and button classes.
 */
add_filter( 'render_block_core/search', 'rfd_blog_render_search' );
function rfd_blog_render_search( string $html ): string {
	$html = rfd_blog_add_classes( $html, array( 'tag_name' => 'input', 'class_name' => 'wp-block-search__input' ), array( 'rfd-input' ) );
	return rfd_blog_add_classes( $html, array( 'tag_name' => 'button', 'class_name' => 'wp-block-search__button' ), array( 'rfd-btn', 'rfd-btn--primary' ) );
}

/**
 * Which door-nav item is the current page: latest, consulting, building, about, or null (404, search).
 */
function rfd_blog_current_nav_key(): ?string {
	if ( is_page( 'consulting' ) ) {
		return 'consulting';
	}
	if ( is_page( 'building' ) ) {
		return 'building';
	}
	if ( is_page( 'about' ) ) {
		return 'about';
	}
	if ( is_singular( 'post' ) ) {
		return rfd_post_lane( (int) get_queried_object_id() ) ?? 'latest';
	}
	if ( is_category() ) {
		$queried = get_queried_object();
		$lane    = $queried instanceof WP_Term ? rfd_lane( $queried->slug ) : null;
		return $lane ?? 'latest';
	}
	if ( is_home() || is_front_page() || is_archive() ) {
		return 'latest';
	}
	return null;
}

/**
 * Header part: mark the current door-nav item with aria-current="page" (the kit draws the underline from
 * it) and drop the data-rfd-nav markers. The template part is static HTML, so this is the only place the
 * current page can be set.
 */
add_filter( 'render_block_core/template-part', 'rfd_blog_render_header_part', 10, 2 );
function rfd_blog_render_header_part( string $html, array $block ): string {
	if ( 'header' !== ( $block['attrs']['slug'] ?? '' ) ) {
		return $html;
	}
	$current   = rfd_blog_current_nav_key();
	$processor = new WP_HTML_Tag_Processor( $html );
	while ( $processor->next_tag( 'a' ) ) {
		$key = $processor->get_attribute( 'data-rfd-nav' );
		if ( ! is_string( $key ) ) {
			continue;
		}
		if ( null !== $current && $key === $current ) {
			$processor->set_attribute( 'aria-current', 'page' );
		}
		$processor->remove_attribute( 'data-rfd-nav' );
	}
	return $processor->get_updated_html();
}

/**
 * Comment form and comment pagination use the kit's form and button classes.
 */
add_filter( 'render_block_core/post-comments-form', 'rfd_blog_render_comment_form' );
function rfd_blog_render_comment_form( string $html ): string {
	$html = rfd_blog_add_classes( $html, array( 'tag_name' => 'textarea' ), array( 'rfd-textarea' ) );
	$html = rfd_blog_add_classes( $html, array( 'tag_name' => 'label' ), array( 'rfd-label' ) );
	$html = rfd_blog_add_classes( $html, array( 'tag_name' => 'input', 'class_name' => 'submit' ), array( 'rfd-btn', 'rfd-btn--primary' ) );
	$html = rfd_blog_add_classes( $html, array( 'tag_name' => 'button', 'class_name' => 'wp-block-button__link' ), array( 'rfd-btn', 'rfd-btn--primary' ) );
	$processor = new WP_HTML_Tag_Processor( $html );
	while ( $processor->next_tag( 'input' ) ) {
		$type = strtolower( (string) $processor->get_attribute( 'type' ) );
		if ( in_array( $type, array( 'text', 'email', 'url' ), true ) ) {
			$processor->add_class( 'rfd-input' );
		}
	}
	return $processor->get_updated_html();
}

add_filter( 'render_block_core/comments-pagination-previous', 'rfd_blog_render_pagination_link' );
add_filter( 'render_block_core/comments-pagination-next', 'rfd_blog_render_pagination_link' );
add_filter( 'render_block_core/comments-pagination-numbers', 'rfd_blog_render_pagination_numbers' );
